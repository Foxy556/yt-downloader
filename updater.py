"""Verificação e aplicação de atualizações via GitHub Releases.

Não depende de `git`: usa somente a API REST pública do GitHub (urllib).

Fluxo:
    1. check_for_update(repo, versao_atual) -> ReleaseInfo | None
    2. download_file(asset_url, destino, progress=...)
    3. apply_update_windows(baixado, exe_atual)  # só para o .exe empacotado
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

API_LATEST = "https://api.github.com/repos/{repo}/releases/latest"
USER_AGENT = "YouTubeDownloaderPro-Updater"
PREFERRED_ASSET_SUFFIX = ".exe"


class UpdateError(Exception):
    """Falha ao consultar ou baixar uma atualização."""


@dataclass
class ReleaseInfo:
    version: str
    tag: str
    notes: str
    page_url: str
    asset_url: str | None
    asset_name: str | None
    asset_size: int


# ---------------------------------------------------------------------------
# Versões
# ---------------------------------------------------------------------------


def parse_version(text: str) -> tuple[int, ...]:
    """'v1.2.3' -> (1, 2, 3). Retorna () se não houver números."""
    numbers = re.findall(r"\d+", (text or "").strip().lstrip("vV"))
    return tuple(int(part) for part in numbers[:4])


def is_newer(latest: str, current: str) -> bool:
    """True se `latest` for uma versão mais nova que `current`."""
    new, old = parse_version(latest), parse_version(current)
    if not new or not old:
        return False
    size = max(len(new), len(old))
    new += (0,) * (size - len(new))
    old += (0,) * (size - len(old))
    return new > old


def format_mb(size) -> str:
    try:
        value = float(size or 0)
    except (TypeError, ValueError):
        return "0 MB"
    if value <= 0:
        return "0 MB"
    return f"{value / 1024 / 1024:.1f} MB"


# ---------------------------------------------------------------------------
# Consulta ao GitHub
# ---------------------------------------------------------------------------


def normalize_repo(repo: str) -> str:
    repo = (repo or "").strip().strip("/")
    for prefix in ("https://github.com/", "http://github.com/", "github.com/"):
        if repo.startswith(prefix):
            repo = repo[len(prefix):]
            break
    if repo.endswith(".git"):
        repo = repo[:-4]
    return repo.strip("/")


def _open(url: str, timeout: float = 15.0):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    return urllib.request.urlopen(request, timeout=timeout)


def _pick_asset(assets: list[dict]) -> dict | None:
    """Prefere o .exe do app; cai para qualquer .exe da release."""
    candidates = [
        asset
        for asset in assets
        if (asset.get("name") or "").lower().endswith(PREFERRED_ASSET_SUFFIX)
    ]
    for asset in candidates:
        if "pro" in (asset.get("name") or "").lower():
            return asset
    return candidates[0] if candidates else None


def fetch_latest_release(repo: str, timeout: float = 15.0) -> ReleaseInfo:
    repo = normalize_repo(repo)
    if not repo or "/" not in repo:
        raise UpdateError(
            'Repositório de atualizações não configurado (use "usuario/repositorio").'
        )

    try:
        with _open(API_LATEST.format(repo=repo), timeout=timeout) as response:
            data = json.load(response)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError(
                "Nenhuma release encontrada nesse repositório "
                "(ou o repositório é privado/inexistente)."
            ) from e
        if e.code in (403, 429):
            raise UpdateError("Limite de consultas ao GitHub atingido. Tente mais tarde.") from e
        raise UpdateError(f"GitHub respondeu HTTP {e.code}.") from e
    except urllib.error.URLError as e:
        raise UpdateError(f"Sem conexão com o GitHub: {getattr(e, 'reason', e)}") from e
    except (ValueError, OSError) as e:
        raise UpdateError("Resposta inesperada do GitHub.") from e

    if not isinstance(data, dict):
        raise UpdateError("Resposta inesperada do GitHub.")

    tag = data.get("tag_name") or data.get("name") or ""
    asset = _pick_asset(data.get("assets") or []) or {}

    return ReleaseInfo(
        version=tag.lstrip("vV"),
        tag=tag,
        notes=data.get("body") or "",
        page_url=data.get("html_url") or "",
        asset_url=asset.get("browser_download_url"),
        asset_name=asset.get("name"),
        asset_size=int(asset.get("size") or 0),
    )


def check_for_update(repo: str, current_version: str, timeout: float = 15.0) -> ReleaseInfo | None:
    """Retorna a release mais nova se ela for mais recente que `current_version`."""
    release = fetch_latest_release(repo, timeout=timeout)
    return release if is_newer(release.version, current_version) else None


# ---------------------------------------------------------------------------
# Download e aplicação
# ---------------------------------------------------------------------------


def download_file(
    url: str,
    dest_path,
    progress=None,
    timeout: float = 60.0,
    chunk_size: int = 64 * 1024,
):
    """Baixa `url` para `dest_path`; `progress(percent, baixado, total)` é opcional."""
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    partial = dest_path.with_name(dest_path.name + ".part")

    try:
        with _open(url, timeout=timeout) as response:
            total = int(response.headers.get("Content-Length") or 0)
            downloaded = 0
            with open(partial, "wb") as handle:
                while True:
                    chunk = response.read(chunk_size)
                    if not chunk:
                        break
                    handle.write(chunk)
                    downloaded += len(chunk)
                    if progress:
                        percent = (downloaded / total * 100.0) if total else 0.0
                        progress(percent, downloaded, total)
    except urllib.error.HTTPError as e:
        partial.unlink(missing_ok=True)
        raise UpdateError(f"Falha ao baixar a atualização (HTTP {e.code}).") from e
    except urllib.error.URLError as e:
        partial.unlink(missing_ok=True)
        raise UpdateError(f"Sem conexão para baixar a atualização: {getattr(e, 'reason', e)}") from e
    except OSError as e:
        partial.unlink(missing_ok=True)
        raise UpdateError(f"Falha ao gravar o arquivo da atualização: {e}") from e

    os.replace(partial, dest_path)
    return dest_path


def apply_update_windows(new_exe, current_exe) -> Path:
    """Substitui o .exe em execução e reinicia o app.

    O Windows não deixa sobrescrever um .exe aberto, então um script .bat
    espera este processo terminar, troca o arquivo e abre a nova versão.
    """
    if not sys.platform.startswith("win"):
        raise UpdateError("A atualização automática só é suportada no Windows.")

    new_exe = Path(new_exe)
    current_exe = Path(current_exe)
    if not new_exe.is_file():
        raise UpdateError("O arquivo baixado da atualização não foi encontrado.")

    pid = os.getpid()
    script = (
        "@echo off\r\n"
        "setlocal\r\n"
        ":wait\r\n"
        f'tasklist /FI "PID eq {pid}" /NH 2>nul | findstr /C:"{pid}" >nul\r\n'
        "if not errorlevel 1 (\r\n"
        "  ping -n 2 127.0.0.1 >nul\r\n"
        "  goto wait\r\n"
        ")\r\n"
        f'move /y "{new_exe}" "{current_exe}" >nul\r\n'
        f'start "" "{current_exe}"\r\n'
        'del "%~f0"\r\n'
    )

    try:
        script.encode("mbcs")
        encoding = "mbcs"
    except (LookupError, UnicodeEncodeError):
        encoding = "utf-8"

    bat_path = Path(tempfile.gettempdir()) / f"ytdl_update_{pid}.bat"
    bat_path.write_text(script, encoding=encoding)

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
        subprocess, "DETACHED_PROCESS", 0
    )
    subprocess.Popen(["cmd", "/c", str(bat_path)], creationflags=flags, close_fds=True)
    return bat_path
