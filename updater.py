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
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, replace
from pathlib import Path

API_LATEST = "https://api.github.com/repos/{repo}/releases/latest"
USER_AGENT = "YouTubeDownloaderPro-Updater"
PREFERRED_ASSET_SUFFIX = ".exe"

# O GitHub só aceita 60 consultas por hora sem autenticação, então a checagem
# guarda a última resposta em disco e usa requisições condicionais:
# - uma resposta 304 ("nada mudou") não consome o limite;
# - checagens automáticas reaproveitam o resultado salvo por até 3 h;
# - dois cliques seguidos não geram duas consultas;
# - depois de um 403/429, espera uma hora antes de tentar de novo.
CACHE_MAX_AGE_AUTO = 3 * 60 * 60
MIN_REQUEST_GAP = 45
RATE_LIMIT_BACKOFF = 60 * 60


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
    # True quando veio do cache porque o GitHub não respondeu agora.
    stale: bool = False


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


def _open(url: str, timeout: float = 15.0, headers: dict | None = None):
    merged = {
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if headers:
        merged.update(headers)
    request = urllib.request.Request(url, headers=merged)
    return urllib.request.urlopen(request, timeout=timeout)


# ---------------------------------------------------------------------------
# Cache da última consulta (ETag + última release vista)
# ---------------------------------------------------------------------------


def _cache_path() -> Path:
    """Arquivo com a última checagem, ao lado do log de atualização."""
    return update_log_path().parent / "update_cache.json"


def _read_cache() -> dict:
    try:
        data = json.loads(_cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_cache(data: dict) -> None:
    try:
        path = _cache_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass  # cache é otimização: falhar aqui não impede checar


def _release_from_cache(raw) -> ReleaseInfo | None:
    if not isinstance(raw, dict) or not raw.get("version"):
        return None
    try:
        return ReleaseInfo(
            version=str(raw.get("version") or ""),
            tag=str(raw.get("tag") or ""),
            notes=str(raw.get("notes") or ""),
            page_url=str(raw.get("page_url") or ""),
            asset_url=raw.get("asset_url") or None,
            asset_name=raw.get("asset_name") or None,
            asset_size=int(raw.get("asset_size") or 0),
        )
    except (TypeError, ValueError):
        return None


def _remember(
    cache: dict,
    repo: str,
    release: ReleaseInfo,
    etag: str | None = None,
    last_modified: str | None = None,
    blocked_until: float = 0.0,
) -> None:
    stored = asdict(release)
    stored.pop("stale", None)
    cache[repo] = {
        "checked_at": time.time(),
        "etag": etag,
        "last_modified": last_modified,
        "release": stored,
        "blocked_until": blocked_until,
    }
    _write_cache(cache)


def _release_from_data(data: dict) -> ReleaseInfo:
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


def fetch_latest_release(
    repo: str, timeout: float = 15.0, max_age: float = 0.0
) -> ReleaseInfo:
    """Última release do repositório, reaproveitando o cache quando possível.

    `max_age` (segundos) permite responder direto do cache sem nenhuma
    requisição — é o que a checagem automática usa. Mesmo sem ele, a consulta é
    condicional (If-None-Match): se nada mudou, o GitHub responde 304 e isso
    não gasta o limite de consultas.
    """
    repo = normalize_repo(repo)
    if not repo or "/" not in repo:
        raise UpdateError(
            'Repositório de atualizações não configurado (use "usuario/repositorio").'
        )

    cache = _read_cache()
    entry = cache.get(repo)
    entry = entry if isinstance(entry, dict) else {}
    cached = _release_from_cache(entry.get("release"))
    now = time.time()
    checked_at = float(entry.get("checked_at") or 0)
    blocked_until = float(entry.get("blocked_until") or 0)
    etag = entry.get("etag") or None
    last_modified = entry.get("last_modified") or None

    if cached is not None:
        if max_age and now - checked_at < max_age:
            return cached
        if now - checked_at < MIN_REQUEST_GAP:
            return cached

    if blocked_until > now:
        if cached is not None:
            return replace(cached, stale=True)
        minutes = max(1, int((blocked_until - now) / 60) + 1)
        raise UpdateError(
            f"O GitHub limitou as consultas por agora. Tente de novo em ~{minutes} min."
        )

    headers = {}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    try:
        with _open(API_LATEST.format(repo=repo), timeout=timeout, headers=headers) as response:
            data = json.load(response)
            etag = response.headers.get("ETag") or etag
            last_modified = response.headers.get("Last-Modified") or last_modified
    except urllib.error.HTTPError as e:
        if e.code == 304 and cached is not None:
            # Nada mudou desde a última checagem: resposta mais barata possível.
            _remember(cache, repo, cached, etag, last_modified)
            return cached
        if e.code == 404:
            raise UpdateError(
                "Nenhuma release encontrada nesse repositório "
                "(ou o repositório é privado/inexistente)."
            ) from e
        if e.code in (403, 429):
            blocked = now + RATE_LIMIT_BACKOFF
            if cached is not None:
                _remember(cache, repo, cached, etag, last_modified, blocked_until=blocked)
                return replace(cached, stale=True)
            _write_cache({**cache, repo: {"checked_at": 0, "blocked_until": blocked}})
            raise UpdateError(
                "O GitHub limitou as consultas por agora. Tente de novo em ~1 hora."
            ) from e
        raise UpdateError(f"GitHub respondeu HTTP {e.code}.") from e
    except urllib.error.URLError as e:
        if cached is not None:
            return replace(cached, stale=True)
        raise UpdateError(f"Sem conexão com o GitHub: {getattr(e, 'reason', e)}") from e
    except (ValueError, OSError) as e:
        if cached is not None:
            return replace(cached, stale=True)
        raise UpdateError("Resposta inesperada do GitHub.") from e

    if not isinstance(data, dict):
        if cached is not None:
            return replace(cached, stale=True)
        raise UpdateError("Resposta inesperada do GitHub.")

    release = _release_from_data(data)
    _remember(cache, repo, release, etag, last_modified)
    return release


def check_for_update(
    repo: str, current_version: str, timeout: float = 15.0, max_age: float = 0.0
) -> ReleaseInfo | None:
    """Retorna a release mais nova se ela for mais recente que `current_version`.

    Se a informação veio do cache por falta de resposta do GitHub e nem assim há
    novidade, avisa que a checagem não pôde ser feita (em vez de dizer que o app
    já está atualizado).
    """
    release = fetch_latest_release(repo, timeout=timeout, max_age=max_age)
    if is_newer(release.version, current_version):
        return release
    if release.stale:
        raise UpdateError(
            "Não foi possível consultar o GitHub agora (limite de consultas ou sem "
            f"conexão). A última checagem salva encontrou a v{release.version}."
        )
    return None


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


def update_log_path() -> Path:
    """Onde o script de atualização registra o que aconteceu."""
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return Path(base) / "YouTubeDownloaderPro" / "update.log"


def _looks_like_exe(path: Path) -> bool:
    """Confere a assinatura MZ para nunca trocar o app por uma página de erro."""
    try:
        with open(path, "rb") as handle:
            return handle.read(2) == b"MZ"
    except OSError:
        return False


def apply_update_windows(new_exe, current_exe) -> Path:
    """Substitui o .exe em execução e reinicia o app.

    O Windows não deixa sobrescrever um .exe aberto, então um script .bat
    espera este processo terminar, troca o arquivo (com novas tentativas) e
    abre a nova versão. O novo .exe é copiado para a pasta do app antes da
    troca, para que a substituição seja um rename no mesmo disco.
    """
    if not sys.platform.startswith("win"):
        raise UpdateError("A atualização automática só é suportada no Windows.")

    new_exe = Path(new_exe)
    current_exe = Path(current_exe)
    if not new_exe.is_file():
        raise UpdateError("O arquivo baixado da atualização não foi encontrado.")
    if not _looks_like_exe(new_exe):
        raise UpdateError("O arquivo baixado não é um executável válido (.exe).")
    if new_exe.stat().st_size < 100_000:
        raise UpdateError("O download da atualização veio incompleto. Tente novamente.")

    # Copia para a pasta do app: move no mesmo disco raramente falha.
    staged = current_exe.parent / f"{current_exe.stem}.update.exe"
    try:
        shutil.copy2(new_exe, staged)
    except OSError as exc:
        raise UpdateError(
            "Não foi possível gravar na pasta do aplicativo "
            f"({exc}). Mova o app para uma pasta com permissão de escrita."
        ) from exc

    pid = os.getpid()
    log_path = update_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)

    script = (
        "@echo off\r\n"
        "setlocal\r\n"
        f'set "LOG={log_path}"\r\n'
        f'set "NEW={staged}"\r\n'
        f'set "CUR={current_exe}"\r\n'
        '>>"%LOG%" echo [%DATE% %TIME%] esperando o app fechar\r\n'
        ":wait\r\n"
        f'tasklist /FI "PID eq {pid}" /NH 2>nul | findstr /C:"{pid}" >nul\r\n'
        "if not errorlevel 1 (\r\n"
        "  ping -n 2 127.0.0.1 >nul\r\n"
        "  goto wait\r\n"
        ")\r\n"
        "set /a tries=0\r\n"
        ":retry\r\n"
        'move /y "%NEW%" "%CUR%" >>"%LOG%" 2>&1\r\n'
        "if not errorlevel 1 goto done\r\n"
        "set /a tries+=1\r\n"
        "if %tries% GEQ 20 goto failed\r\n"
        "ping -n 2 127.0.0.1 >nul\r\n"
        "goto retry\r\n"
        ":done\r\n"
        '>>"%LOG%" echo [%DATE% %TIME%] atualizado; abrindo a nova versao\r\n'
        'start "" "%CUR%"\r\n'
        "goto cleanup\r\n"
        ":failed\r\n"
        '>>"%LOG%" echo [%DATE% %TIME%] ERRO: nao foi possivel substituir o exe\r\n'
        'start "" "%CUR%"\r\n'
        ":cleanup\r\n"
        'del "%~f0"\r\n'
    )

    try:
        script.encode("mbcs")
        encoding = "mbcs"
    except (LookupError, UnicodeEncodeError):
        encoding = "utf-8"

    bat_path = Path(tempfile.gettempdir()) / f"ytdl_update_{pid}.bat"
    # Em bytes: write_text converteria cada \n em \r\n de novo e o .bat ficaria
    # com \r\r\n (os rótulos e o goto quebram e nada é substituído).
    bat_path.write_bytes(script.encode(encoding))

    # CREATE_NO_WINDOW (sem DETACHED_PROCESS): o script precisa sobreviver ao
    # fechamento do app — com DETACHED_PROCESS ele morre junto e nada é trocado.
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        ["cmd", "/c", str(bat_path)],
        creationflags=flags,
        close_fds=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return bat_path
