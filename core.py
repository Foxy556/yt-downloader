"""Núcleo do YouTube Downloader Pro: persistência, yt-dlp e utilidades.

Sem qualquer dependência de interface gráfica — usado pelo app Qt (ui.py)
e pelos testes (test_integration.py).

Classes/funções principais
-------------------------
Database          : histórico de downloads em SQLite
Settings          : preferências em JSON
base_ydl_opts     : opções comuns do yt-dlp
analyze_video     : metadados (título, canal, duração, miniatura)
list_formats      : listagem de formatos disponíveis
download_one      : baixa um vídeo/áudio com progresso e cancelamento
download_queue    : baixa uma lista de URLs em sequência
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import urllib.request
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from yt_dlp import YoutubeDL
from yt_dlp.utils import sanitize_filename

APP_NAME = "YouTube Downloader Pro"
APP_ID = "YouTubeDownloaderPro"
APP_VERSION = "1.6.2"

# Repositório usado para buscar atualizações (formato "usuario/repositorio").
# Deixe vazio para desativar a verificação automática.
GITHUB_REPO = "Foxy556/yt-downloader"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/121.0.0.0 Safari/537.36"
)

QUALITIES = ["best", "1080p", "720p", "480p", "360p", "worst"]
BITRATES = ["320", "256", "192", "128"]


# ---------------------------------------------------------------------------
# Caminhos e utilitários
# ---------------------------------------------------------------------------


def app_data_dir() -> Path:
    """Pasta de dados do usuário (não depende do diretório de execução)."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if base:
        path = Path(base) / APP_ID
    else:
        path = Path.home() / f".{APP_ID.lower()}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_download_dir() -> Path:
    home = Path.home()
    for name in ("Videos", "Downloads"):
        candidate = home / name
        if candidate.is_dir():
            return candidate / APP_NAME
    return home / APP_NAME


def _legacy_base_dirs() -> list[Path]:
    """Onde versões antigas gravavam os dados (cwd / pasta do .exe)."""
    dirs: list[Path] = []
    if getattr(sys, "frozen", False):
        try:
            dirs.append(Path(sys.executable).resolve().parent)
        except OSError:
            pass
    try:
        dirs.append(Path(__file__).resolve().parent)
    except NameError:
        pass
    try:
        dirs.append(Path.cwd())
    except OSError:
        pass
    return dirs


def _migrate_legacy_file(relatives: tuple[Path, ...], target: Path) -> None:
    """Copia um arquivo de dados antigo para o novo local, se o novo não existir."""
    target = Path(target)
    if target.exists():
        return
    for base in _legacy_base_dirs():
        for rel in relatives:
            src = base / rel
            try:
                if src.is_file() and src.resolve() != target.resolve():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, target)
                    print(f"[migração] {src} -> {target}")
                    return
            except OSError:
                continue


def _is_probably_url(s: str) -> bool:
    s = (s or "").strip().lower()
    return s.startswith("http://") or s.startswith("https://")


def is_playlist_url(s: str) -> bool:
    s = (s or "").strip().lower()
    return _is_probably_url(s) and ("list=" in s or "/playlist" in s)


def download_thumbnail(thumbnail_url, video_title, out_dir):
    """Baixa a miniatura do vídeo. Retorna o caminho ou None em caso de falha."""
    if not thumbnail_url:
        return None

    try:
        thumb_dir = Path(out_dir) / "thumbnails"
        thumb_dir.mkdir(parents=True, exist_ok=True)

        safe_title = sanitize_filename(video_title or "thumb", restricted=True) or "thumb"
        thumb_file = thumb_dir / f"{safe_title}.jpg"

        request = urllib.request.Request(thumbnail_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=15) as response:
            if getattr(response, "status", 200) != 200:
                return None
            data = response.read()
        if not data:
            return None
        thumb_file.write_bytes(data)
        return str(thumb_file)
    except Exception as e:  # rede, TLS, disco...
        print(f"Erro ao baixar miniatura: {e}")
    return None


def format_duration(seconds) -> str:
    try:
        total = int(seconds or 0)
    except (TypeError, ValueError):
        return "--:--"
    if total <= 0:
        return "--:--"
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours:d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:d}:{secs:02d}"


def format_bytes(size) -> str:
    try:
        value = float(size or 0)
    except (TypeError, ValueError):
        return ""
    if value <= 0:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return ""


def open_path(path: str) -> None:
    """Abre um arquivo ou pasta no aplicativo padrão do sistema."""
    if not path:
        return
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


class DownloadCancelled(Exception):
    """Levantada dentro do progress hook para abortar um download."""


# ---------------------------------------------------------------------------
# Persistência
# ---------------------------------------------------------------------------


class Database:
    def __init__(self, db_path=None):
        if db_path is None:
            self.db_path = app_data_dir() / "history.db"
            _migrate_legacy_file(
                (Path("downloads") / "history.db", Path("dist") / "downloads" / "history.db"),
                self.db_path,
            )
        else:
            self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def _connect(self):
        """Conexão SQLite que sempre fecha (o `with` do sqlite3 só faz commit)."""
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self):
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL,
                        url TEXT NOT NULL,
                        video_path TEXT,
                        thumbnail_path TEXT,
                        download_date TEXT,
                        duration INTEGER,
                        uploader TEXT
                    )
                    """
                )
        except sqlite3.Error as e:
            print(f"Erro ao inicializar banco de dados: {e}")

    def add_to_history(self, title, url, video_path, thumbnail_path, duration=0, uploader=""):
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO history
                        (title, url, video_path, thumbnail_path, download_date, duration, uploader)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        title,
                        url,
                        video_path,
                        thumbnail_path,
                        datetime.now().isoformat(timespec="seconds"),
                        duration,
                        uploader,
                    ),
                )
        except sqlite3.Error as e:
            print(f"Erro ao adicionar ao histórico: {e}")

    def get_history(self):
        """Retorna todo o histórico, mais recente primeiro."""
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT * FROM history ORDER BY download_date DESC, id DESC"
                ).fetchall()
        except sqlite3.Error as e:
            print(f"Erro ao buscar histórico: {e}")
            return []

        return [
            {
                "id": row[0],
                "title": row[1],
                "url": row[2],
                "video_path": row[3],
                "thumbnail_path": row[4],
                "download_date": row[5] or "",
                "duration": row[6] or 0,
                "uploader": row[7] or "",
            }
            for row in rows
        ]

    def delete_from_history(self, history_id):
        try:
            with self._connect() as conn:
                conn.execute("DELETE FROM history WHERE id = ?", (history_id,))
        except sqlite3.Error as e:
            print(f"Erro ao deletar do histórico: {e}")

    def clear_history(self):
        try:
            with self._connect() as conn:
                conn.execute("DELETE FROM history")
        except sqlite3.Error as e:
            print(f"Erro ao limpar o histórico: {e}")


class Settings:
    DEFAULT_SETTINGS = {
        "theme": "dark",
        "last_out_dir": "",
        "format": "mp4",
        "quality": "best",
        "mp3_bitrate": "192",
        "cookies_file": "",
        "compat_mode": True,
        "auto_update_check": True,
        "window_geometry": "",
    }

    def __init__(self, settings_path=None):
        if settings_path is None:
            self.settings_path = app_data_dir() / "settings.json"
            _migrate_legacy_file(
                (Path("settings.json"), Path("dist") / "settings.json"), self.settings_path
            )
        else:
            self.settings_path = Path(settings_path)
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.default_settings = dict(self.DEFAULT_SETTINGS)
        self.settings = self.default_settings.copy()
        self.load_settings()

    def load_settings(self):
        if self.settings_path.exists():
            try:
                with open(self.settings_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self.settings.update(data)
            except Exception as e:
                print(f"Erro ao carregar configurações: {e}")
        else:
            self.save_settings()

        # Compatibilidade com versões antigas
        if self.settings.get("theme") not in ("light", "dark"):
            self.settings["theme"] = "dark"

    def save_settings(self):
        try:
            with open(self.settings_path, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"Erro ao salvar configurações: {e}")

    def get(self, key, fallback=None):
        if key in self.settings:
            return self.settings[key]
        if fallback is not None:
            return fallback
        return self.default_settings.get(key)

    def set(self, key, value):
        self.settings[key] = value
        self.save_settings()


# ---------------------------------------------------------------------------
# yt-dlp
# ---------------------------------------------------------------------------


def base_ydl_opts(cookies_file: str = "", compat_mode: bool = True) -> dict:
    """Opções comuns a todas as chamadas do yt-dlp."""
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "retries": 10,
        "fragment_retries": 10,
        "extractor_retries": 5,
        "socket_timeout": 30,
        "format_sort": ["res:1080", "ext:mp4:m4a", "codec:h264", "br", "fps"],
        "http_headers": {
            "User-Agent": USER_AGENT,
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    }
    opts["js_runtimes"] = {"node": {}}
    if cookies_file:
        opts["cookiefile"] = cookies_file
    if compat_mode:
        clients = ["web_embedded", "tv", "web_safari"]
    else:
        clients = ["web_embedded", "default"]
    opts["extractor_args"] = {"youtube": {"player_client": clients}}
    return opts


def _video_format(quality: str, format_sort: list[str] | None = None):
    """Seletor de formato do yt-dlp. O lado menor da resolução define a qualidade.

    Em vídeos verticais (Shorts), o lado menor é a largura;
    em vídeos horizontais, é a altura.
    """
    if quality in {"1080p", "720p", "480p", "360p"}:
        limit = int(quality.replace("p", ""))

        def selector(ctx):
            formats = ctx.get("formats") or []
            vertical = any(
                f.get("width") and f.get("height") and f["width"] < f["height"]
                for f in formats
            )
            side = "width" if vertical else "height"
            spec = (
                f"best[{side}<={limit}][ext=mp4]/"
                f"bestvideo[{side}<={limit}][ext=mp4]+bestaudio[ext=m4a]/"
                f"bestvideo[{side}<={limit}]+bestaudio/"
                f"best[{side}<={limit}]/best"
            )
            helper = YoutubeDL(
                {"quiet": True, "format_sort": format_sort or []}, auto_init=False
            )
            return helper.build_format_selector(spec)(ctx)

        return selector
    if quality == "worst":
        return "worst"
    return "bv*+ba/b"


def analyze_video(url: str, cookies_file: str = "", compat_mode: bool = True) -> dict:
    """Metadados do vídeo (sem baixar). Levanta exceção em caso de falha."""
    opts = base_ydl_opts(cookies_file, compat_mode)
    opts.update({"skip_download": True, "noplaylist": True})
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if isinstance(info, dict) and info.get("_type") == "playlist":
        entries = info.get("entries") or []
        info = entries[0] if entries else {}

    info = info or {}
    return {
        "title": info.get("title") or "Título indisponível",
        "uploader": info.get("uploader") or info.get("channel") or "Desconhecido",
        "duration": info.get("duration") or 0,
        "filesize": info.get("filesize") or info.get("filesize_approx") or 0,
        "thumbnail": info.get("thumbnail") or "",
    }


def list_formats(url: str, cookies_file: str = "", compat_mode: bool = True) -> list[str]:
    """Linhas de texto descrevendo cada formato disponível."""
    opts = base_ydl_opts(cookies_file, compat_mode)
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)

    formats = (info or {}).get("formats") or []
    lines = [f"Formatos encontrados: {len(formats)}", ""]
    lines.append("id | ext | resolução | fps | vcodec | acodec | abr | nota")
    lines.append("-" * 92)
    for f in formats:
        width, height = f.get("width"), f.get("height")
        if width and height:
            resolution = f"{width}x{height}"
        elif height:
            resolution = f"{height}p"
        else:
            resolution = ""
        abr = f.get("abr")
        lines.append(
            f"{f.get('format_id', '')} | {f.get('ext', '')} | {resolution} | "
            f"{f.get('fps') or ''} | {f.get('vcodec') or ''} | {f.get('acodec') or ''} | "
            f"{int(abr) if abr else ''} | {f.get('format_note') or ''}"
        )
    return lines


def download_one(
    url: str,
    options: dict,
    *,
    cancel: threading.Event | None = None,
    on_progress=None,
    on_log=None,
    label: str = "",
) -> dict:
    """Baixa uma URL. Retorna os dados do vídeo baixado.

    on_progress(percent, texto) e on_log(texto) são chamados da thread de trabalho.
    Levanta DownloadCancelled se `cancel` for acionado.
    """
    cancel = cancel or threading.Event()
    on_log = on_log or (lambda _t: None)
    on_progress = on_progress or (lambda _p, _t: None)

    fmt = options["fmt"]
    quality = options["quality"]
    bitrate = options["bitrate"]
    out_dir = options["out_dir"]
    cookies_file = options["cookies_file"]
    compat_mode = options["compat_mode"]

    def hook(data: dict) -> None:
        if cancel.is_set():
            raise DownloadCancelled()
        status = data.get("status")
        if status == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            downloaded = data.get("downloaded_bytes") or 0
            percent = (downloaded / total * 100.0) if total else 0.0
            speed = data.get("speed") or 0
            eta = data.get("eta")
            parts = [f"Baixando… {percent:.1f}%"]
            if speed:
                parts.append(f"{speed / 1024 / 1024:.2f} MB/s")
            if eta is not None:
                parts.append(f"restam {format_duration(eta)}")
            on_progress(percent, label + "  •  ".join(parts))
        elif status == "finished":
            on_progress(100.0, f"{label}Processando (FFmpeg)…")

    ydl_opts = base_ydl_opts(cookies_file, compat_mode)
    ydl_opts.update(
        {
            "outtmpl": os.path.join(out_dir, "%(title)s [%(id)s].%(ext)s"),
            "noplaylist": True,
            "progress_hooks": [hook],
        }
    )

    if fmt == "mp3":
        ydl_opts["format"] = "bestaudio/best"
        ydl_opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": bitrate or "192",
            }
        ]
    elif fmt == "m4a":
        ydl_opts["format"] = "bestaudio[ext=m4a]/bestaudio/best"
        ydl_opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "m4a",
            }
        ]
    else:
        ydl_opts["format"] = _video_format(quality, ydl_opts.get("format_sort"))
        ydl_opts["merge_output_format"] = "mp4"

    on_log(f"URL: {url}")
    on_log(f"Destino: {out_dir}")
    on_log(
        f"Formato: {fmt.upper()}"
        + (f" ({bitrate} kbps)" if fmt == "mp3" else f" | Qualidade: {quality}")
    )
    on_log(f"Cookies: {cookies_file if cookies_file else '(não usado)'}")
    on_log(f"Compatibilidade: {'ON' if compat_mode else 'OFF'}")
    on_log("")

    info = None
    try:
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except Exception as e:
        if fmt == "mp4" and "Requested format is not available" in str(e):
            on_log("Formato solicitado indisponível. Tentando novamente com format=best…")
            ydl_opts.pop("format", None)
            ydl_opts.pop("merge_output_format", None)
            with YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
        else:
            raise

    info = info or {}
    title = info.get("title") or "Sem título"
    video_path = info.get("requested_downloads", [{}])[0].get("filepath") if info.get(
        "requested_downloads"
    ) else (info.get("_filename") or info.get("filepath") or "")

    return {
        "title": title,
        "url": url,
        "video_path": video_path or "",
        "thumbnail_path": download_thumbnail(info.get("thumbnail"), title, out_dir),
        "duration": info.get("duration") or 0,
        "uploader": info.get("uploader") or info.get("channel") or "Desconhecido",
    }


def extract_playlist_items(
    url: str, cookies_file: str = "", compat_mode: bool = True
) -> dict:
    """Extrai título e lista de vídeos ({url, title}) de uma playlist."""
    opts = base_ydl_opts(cookies_file, compat_mode)
    opts.update({"extract_flat": "in_playlist", "skip_download": True})
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False) or {}

    entries = info.get("entries") or []
    items: list[dict[str, str]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        vid_url = entry.get("url") or entry.get("webpage_url") or ""
        if vid_url and not _is_probably_url(vid_url):
            vid_url = f"https://www.youtube.com/watch?v={vid_url}"
        if not vid_url:
            continue
        items.append(
            {
                "url": vid_url,
                "title": entry.get("title") or vid_url,
            }
        )
    return {
        "title": info.get("title") or "Playlist",
        "items": items,
    }


def download_queue(
    urls: list[str],
    options: dict,
    *,
    cancel: threading.Event | None = None,
    on_progress=None,
    on_log=None,
    on_item=None,
) -> int:
    """Baixa as URLs em sequência. on_item(index, status). Retorna nº de falhas."""
    failed = 0
    total = len(urls)
    for index, url in enumerate(urls, start=1):
        if cancel is not None and cancel.is_set():
            if on_item:
                on_item(index - 1, "Cancelado")
            continue
        if on_item:
            on_item(index, "Baixando")
        label = f"[{index}/{total}]  "
        try:
            download_one(
                url,
                options,
                cancel=cancel,
                on_progress=on_progress,
                on_log=on_log,
                label=label,
            )
            if on_item:
                on_item(index, "Concluído")
        except Exception:
            failed += 1
            if on_item:
                on_item(index, "Falhou")
    return failed
