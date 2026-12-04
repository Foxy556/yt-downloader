"""Ponto de entrada do YouTube Downloader Pro (Desktop Qt6).

Reexporta símbolos de `core` para manter compatibilidade com `test_integration.py`
e inicia a interface gráfica em `ui.py`.
"""

from __future__ import annotations

from core import (  # noqa: F401
    APP_ID,
    APP_NAME,
    APP_VERSION,
    GITHUB_REPO,
    Database,
    DownloadCancelled,
    Settings,
    _is_probably_url,
    app_data_dir,
    default_download_dir,
    download_thumbnail,
    format_bytes,
    format_duration,
    open_path,
)
from ui import run_app


def main() -> None:
    run_app()


if __name__ == "__main__":
    main()
