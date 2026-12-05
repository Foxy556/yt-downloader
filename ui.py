"""Interface gráfica moderna (PySide6 / Qt6) do YouTube Downloader Pro.

Inspirada no visual Material 3 do app mobile: cards com bordas suaves,
botões segmentados, chips de status na fila, preview com miniatura e
alternância entre tema Claro e Escuro.
"""

from __future__ import annotations

import sys
import tempfile
import threading
import traceback
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import core
import updater
from intro import IntroWindow

# ---------------------------------------------------------------------------
# Temas (Claro / Escuro) alinhados ao app mobile (#E03131)
# ---------------------------------------------------------------------------

THEMES: dict[str, dict[str, str]] = {
    "light": {
        "name": "Claro",
        "bg": "#F6F7F9",
        "surface": "#FFFFFF",
        "surface_alt": "#EEF0F4",
        "text": "#11161C",
        "muted": "#667085",
        "accent": "#E03131",
        "accent_hover": "#C92A2A",
        "accent_soft": "#FDECEC",
        "accent_text": "#FFFFFF",
        "border": "#E2E5EB",
        "input_bg": "#FFFFFF",
        "log_bg": "#0E1116",
        "log_fg": "#DDE3EA",
        "success": "#2F9E44",
        "danger": "#C92A2A",
    },
    "dark": {
        "name": "Escuro",
        "bg": "#0D1117",
        "surface": "#151A21",
        "surface_alt": "#1E242C",
        "text": "#E6EDF3",
        "muted": "#8B95A3",
        "accent": "#FF4D4D",
        "accent_hover": "#E23A3A",
        "accent_soft": "#2D181B",
        "accent_text": "#FFFFFF",
        "border": "#262D36",
        "input_bg": "#0D1117",
        "log_bg": "#080B0F",
        "log_fg": "#D7E0EA",
        "success": "#69DB7C",
        "danger": "#FF6B6B",
    },
}


# Aparência do menu de tema: automático (segue o Windows), claro ou escuro.
APPEARANCES: tuple[tuple[str, str], ...] = (
    ("system", "Sistema"),
    ("light", "Claro"),
    ("dark", "Escuro"),
)

# Cores de destaque disponíveis no menu de tema.
ACCENTS: tuple[tuple[str, str], ...] = (
    ("Vermelho", "#E03131"),
    ("Laranja", "#E8590C"),
    ("Rosa", "#C2255C"),
    ("Roxo", "#7048E8"),
    ("Azul", "#1971C2"),
    ("Verde", "#2F9E44"),
)


def _mix(color_a: str, color_b: str, ratio: float) -> QColor:
    """Mistura color_a com color_b (0 = a, 1 = b)."""
    a, b = QColor(color_a), QColor(color_b)
    return QColor(
        round(a.red() + (b.red() - a.red()) * ratio),
        round(a.green() + (b.green() - a.green()) * ratio),
        round(a.blue() + (b.blue() - a.blue()) * ratio),
    )


def system_theme_name() -> str:
    """Tema claro/escuro configurado no sistema operacional."""
    hints = QApplication.styleHints()
    try:
        return "dark" if hints.colorScheme() == Qt.ColorScheme.Dark else "light"
    except AttributeError:  # Qt sem suporte a colorScheme
        return "dark"


def theme_with_accent(base: dict[str, str], accent_hex: str) -> dict[str, str]:
    """Aplica uma cor de destaque sobre o tema base, derivando hover e tom suave."""
    theme = dict(base)
    accent = QColor(accent_hex)
    if not accent.isValid():
        return theme
    theme["accent"] = accent.name()
    theme["accent_hover"] = _mix(accent.name(), "#000000", 0.18).name()
    theme["accent_soft"] = _mix(theme["surface"], accent.name(), 0.14).name()
    luminance = (0.299 * accent.red() + 0.587 * accent.green() + 0.114 * accent.blue()) / 255
    theme["accent_text"] = "#FFFFFF" if luminance < 0.65 else "#11161C"
    return theme


def build_stylesheet(t: dict[str, str]) -> str:
    return f"""
    QMainWindow, QDialog {{
        background-color: {t['bg']};
        color: {t['text']};
        font-family: "Segoe UI", "Inter", sans-serif;
        font-size: 13px;
    }}
    QWidget {{
        color: {t['text']};
    }}
    QScrollArea {{
        border: none;
        background-color: transparent;
    }}
    QScrollArea > QWidget > QWidget {{
        background-color: transparent;
    }}
    QFrame#HeaderBar {{
        background-color: {t['surface']};
        border-bottom: 1px solid {t['border']};
    }}
    QFrame#NavRail {{
        background-color: {t['surface']};
        border-right: 1px solid {t['border']};
    }}
    QFrame#SectionCard {{
        background-color: {t['surface']};
        border: 1px solid {t['border']};
        border-radius: 16px;
    }}
    QLabel#CardTitle {{
        color: {t['muted']};
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 1.3px;
    }}
    QLabel#PageTitle {{
        color: {t['text']};
        font-size: 21px;
        font-weight: 700;
    }}
    QLabel#PageSubtitle {{
        color: {t['muted']};
        font-size: 12px;
    }}
    QLabel#VersionChip {{
        background-color: {t['accent_soft']};
        color: {t['accent']};
        border-radius: 9px;
        padding: 3px 9px;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel#StatusPill {{
        background-color: {t['surface_alt']};
        border: 1px solid {t['border']};
        border-radius: 11px;
        padding: 8px 10px;
        color: {t['muted']};
        font-size: 11px;
    }}
    QFrame#Divider {{
        background-color: {t['border']};
        border: none;
    }}
    QLabel#MutedText {{
        color: {t['muted']};
        font-size: 12px;
    }}
    QLineEdit, QComboBox {{
        background-color: {t['input_bg']};
        color: {t['text']};
        border: 1px solid {t['border']};
        border-radius: 10px;
        padding: 9px 12px;
        min-height: 20px;
        selection-background-color: {t['accent']};
        selection-color: {t['accent_text']};
    }}
    QComboBox QAbstractItemView {{
        background-color: {t['surface']};
        color: {t['text']};
        border: 1px solid {t['border']};
        border-radius: 10px;
        padding: 4px;
        selection-background-color: {t['accent_soft']};
        selection-color: {t['accent']};
        outline: none;
    }}
    QLineEdit:focus, QComboBox:focus {{
        border: 1.5px solid {t['accent']};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QPushButton {{
        background-color: {t['surface_alt']};
        color: {t['text']};
        border: 1px solid {t['border']};
        border-radius: 10px;
        padding: 9px 16px;
        font-weight: 600;
    }}
    QPushButton:hover {{
        background-color: {t['border']};
        border-color: {t['muted']};
    }}
    QPushButton:pressed {{
        background-color: {t['surface_alt']};
    }}
    QPushButton:disabled {{
        opacity: 0.5;
        color: {t['muted']};
    }}
    QPushButton#PrimaryBtn {{
        background-color: {t['accent']};
        color: {t['accent_text']};
        border: none;
        padding: 10px 18px;
        font-size: 13px;
    }}
    QPushButton#PrimaryBtn:hover {{
        background-color: {t['accent_hover']};
    }}
    QPushButton#TonalBtn {{
        background-color: {t['accent_soft']};
        color: {t['accent']};
        border: 1px solid {t['border']};
    }}
    QPushButton#TonalBtn:hover {{
        border: 1px solid {t['accent']};
    }}
    QPushButton#NavBtn {{
        background-color: transparent;
        border: none;
        border-radius: 12px;
        padding: 11px 14px;
        text-align: left;
        font-weight: 600;
        font-size: 13px;
        color: {t['muted']};
    }}
    QPushButton#NavBtn:hover {{
        background-color: {t['surface_alt']};
        color: {t['text']};
    }}
    QPushButton#NavBtn[active="true"] {{
        background-color: {t['accent_soft']};
        color: {t['accent']};
        font-weight: 700;
    }}
    QPushButton#SegBtn {{
        background-color: {t['surface_alt']};
        color: {t['muted']};
        border: 1px solid {t['border']};
        border-radius: 10px;
        padding: 9px 14px;
    }}
    QPushButton#SegBtn:checked {{
        background-color: {t['accent']};
        color: {t['accent_text']};
        border-color: {t['accent']};
    }}
    QProgressBar {{
        background-color: {t['surface_alt']};
        border: none;
        border-radius: 5px;
        height: 8px;
        text-align: center;
    }}
    QProgressBar::chunk {{
        background-color: {t['accent']};
        border-radius: 5px;
    }}
    QListWidget, QTableWidget {{
        background-color: {t['surface']};
        border: 1px solid {t['border']};
        border-radius: 12px;
        outline: none;
        gridline-color: {t['border']};
    }}
    QTableWidget::item {{
        padding: 7px 10px;
        border: none;
    }}
    QTableWidget::item:selected {{
        background-color: {t['accent_soft']};
        color: {t['text']};
    }}
    QListWidget::item {{
        padding: 2px 0px;
        border-radius: 8px;
    }}
    QListWidget::item:selected {{
        background-color: {t['accent_soft']};
        color: {t['text']};
    }}
    QHeaderView::section {{
        background-color: {t['surface_alt']};
        color: {t['muted']};
        border: none;
        border-bottom: 1px solid {t['border']};
        padding: 8px;
        font-weight: 600;
        font-size: 12px;
    }}
    QPlainTextEdit#LogBox {{
        background-color: {t['log_bg']};
        color: {t['log_fg']};
        border: 1px solid {t['border']};
        border-radius: 10px;
        font-family: "Consolas", "Cascadia Mono", monospace;
        font-size: 12px;
        padding: 10px;
    }}
    QCheckBox {{
        spacing: 8px;
    }}
    QMenu {{
        background-color: {t['surface']};
        color: {t['text']};
        border: 1px solid {t['border']};
        border-radius: 10px;
        padding: 6px;
    }}
    QMenu::item {{
        padding: 7px 24px 7px 14px;
        border-radius: 8px;
    }}
    QMenu::item:selected {{
        background-color: {t['accent_soft']};
        color: {t['accent']};
    }}
    QMenu::separator {{
        height: 1px;
        background: {t['border']};
        margin: 5px 8px;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 4px 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {t['border']};
        border-radius: 4px;
        min-height: 40px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {t['muted']};
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 2px 4px;
    }}
    QScrollBar::handle:horizontal {{
        background: {t['border']};
        border-radius: 4px;
        min-width: 40px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background: {t['muted']};
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        width: 0px;
        height: 0px;
        border: none;
        background: transparent;
    }}
    QScrollBar::add-page, QScrollBar::sub-page {{
        background: transparent;
    }}
    QPlainTextEdit#LogBox {{
        selection-background-color: {t['accent']};
        selection-color: {t['accent_text']};
    }}
    """


# ---------------------------------------------------------------------------
# Threading helpers
# ---------------------------------------------------------------------------


class _WorkerSignals(QObject):
    finished = Signal(object)
    error = Signal(object)
    progress = Signal(float, str)
    log = Signal(str)
    item_status = Signal(int, str)


class _TaskRunnable(QRunnable):
    def __init__(self, fn) -> None:
        super().__init__()
        self.fn = fn
        self.signals = _WorkerSignals()

    def run(self) -> None:
        try:
            result = self.fn(self.signals)
            self.signals.finished.emit(result)
        except Exception as exc:
            self.signals.error.emit(exc)


# ---------------------------------------------------------------------------
# Componentes visuais reutilizáveis
# ---------------------------------------------------------------------------


class SectionCard(QFrame):
    """Cartão com título em caixa alta e bordas arredondadas (estilo mobile)."""

    def __init__(self, title: str, trailing: QWidget | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionCard")
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 15, 18, 18)
        root.setSpacing(12)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel(title.upper())
        lbl.setObjectName("CardTitle")
        header.addWidget(lbl)
        header.addStretch()
        if trailing is not None:
            header.addWidget(trailing)
        root.addLayout(header)

        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(12)
        root.addLayout(self.body)


class ComboBox(QComboBox):
    """ComboBox com seta desenhada à mão (o QSS remove a seta nativa)."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._chevron = QColor("#8B95A3")

    def set_chevron_color(self, color: str) -> None:
        self._chevron = QColor(color)
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(self._chevron, 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        x = self.width() - 16
        y = self.height() / 2 - 2
        painter.drawLine(QPointF(x - 4, y), QPointF(x, y + 4))
        painter.drawLine(QPointF(x, y + 4), QPointF(x + 4, y))
        painter.end()


def page_heading(title: str, subtitle: str) -> QWidget:
    """Título grande e subtítulo de uma página."""
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 2)
    layout.setSpacing(2)

    title_lbl = QLabel(title)
    title_lbl.setObjectName("PageTitle")
    layout.addWidget(title_lbl)

    sub_lbl = QLabel(subtitle)
    sub_lbl.setObjectName("PageSubtitle")
    sub_lbl.setWordWrap(True)
    layout.addWidget(sub_lbl)
    return box


def make_app_icon(accent_hex: str = "#E03131") -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(accent_hex))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    p.setBrush(QColor("#FFFFFF"))
    # Seta simples de download
    p.drawRoundedRect(28, 16, 8, 20, 3, 3)
    p.drawPolygon([
        pix.rect().center() + QPoint_offset(0, 14),
        pix.rect().center() + QPoint_offset(-13, 0),
        pix.rect().center() + QPoint_offset(13, 0),
    ])
    p.drawRoundedRect(18, 46, 28, 5, 2, 2)
    p.end()
    return QIcon(pix)


def QPoint_offset(dx: int, dy: int):
    from PySide6.QtCore import QPoint

    return QPoint(dx, dy)


def make_status_chip(status: str, theme: dict[str, str]) -> QLabel:
    colors = {
        "Na fila": theme["muted"],
        "Baixando": theme["accent"],
        "Concluído": theme["success"],
        "Falhou": theme["danger"],
        "Cancelado": theme["muted"],
    }
    color = colors.get(status, theme["muted"])
    chip = QLabel(status)
    chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
    chip.setStyleSheet(
        f"color: {color}; background-color: {theme['surface_alt']}; "
        f"border: 1px solid {color}; border-radius: 10px; "
        f"padding: 2px 10px; font-size: 11px; font-weight: 700;"
    )
    return chip


# ---------------------------------------------------------------------------
# Diálogo de atualização
# ---------------------------------------------------------------------------


class UpdateDialog(QDialog):
    def __init__(self, parent: "MainWindow", info: updater.ReleaseInfo) -> None:
        super().__init__(parent)
        self.app_win = parent
        self.info = info
        self.setWindowTitle("Atualização disponível")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title = QLabel(f"Nova versão disponível: v{info.version}")
        font = QFont()
        font.setPointSize(13)
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)

        sub = QLabel(f"Versão atual: v{core.APP_VERSION}  •  Tag: {info.tag}")
        sub.setObjectName("MutedText")
        layout.addWidget(sub)

        if info.stale:
            stale_lbl = QLabel(
                "Resultado da última checagem salva — o GitHub não respondeu agora."
            )
            stale_lbl.setObjectName("MutedText")
            layout.addWidget(stale_lbl)

        if info.notes:
            notes = QPlainTextEdit(info.notes)
            notes.setReadOnly(True)
            notes.setMaximumHeight(140)
            layout.addWidget(notes)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.status_lbl = QLabel("")
        self.status_lbl.setObjectName("MutedText")
        layout.addWidget(self.status_lbl)

        btns = QHBoxLayout()
        btns.addStretch()
        self.later_btn = QPushButton("Depois")
        self.later_btn.clicked.connect(self.reject)
        btns.addWidget(self.later_btn)

        self.install_btn = QPushButton("Atualizar agora")
        self.install_btn.setObjectName("PrimaryBtn")
        self.install_btn.clicked.connect(self._start_update)
        btns.addWidget(self.install_btn)
        layout.addLayout(btns)

    @staticmethod
    def _can_write_beside_app() -> bool:
        """A troca do .exe precisa de permissão de escrita na pasta do app."""
        probe = Path(sys.executable).parent / ".write_test"
        try:
            probe.write_bytes(b"1")
            probe.unlink()
            return True
        except OSError:
            return False

    def _start_update(self) -> None:
        if not getattr(sys, "frozen", False) or not self.info.asset_url:
            if self.info.page_url:
                core.open_path(self.info.page_url)
            self.accept()
            return

        if not self._can_write_beside_app():
            self.status_lbl.setText("Sem permissão de escrita na pasta do aplicativo.")
            QMessageBox.warning(
                self,
                "Atualização",
                "Não é possível substituir o executável: a pasta "
                f"\n{Path(sys.executable).parent}\n\nnão permite escrita.\n\n"
                "Mova o app para outra pasta (Documentos, Área de Trabalho…) "
                "ou baixe a nova versão manualmente.",
            )
            if self.info.page_url:
                core.open_path(self.info.page_url)
            return

        self.install_btn.setEnabled(False)
        self.later_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.status_lbl.setText("Baixando atualização…")

        dest = Path(tempfile.gettempdir()) / (self.info.asset_name or "YouTube_Downloader_Pro_new.exe")

        def job(signals: _WorkerSignals):
            return updater.download_file(
                self.info.asset_url,
                dest,
                progress=lambda pct, done, total: signals.progress.emit(
                    pct, f"Baixando… {pct:.0f}% ({updater.format_mb(done)} / {updater.format_mb(total)})"
                ),
            )

        runnable = _TaskRunnable(job)
        runnable.signals.progress.connect(self._on_progress)
        runnable.signals.finished.connect(self._on_downloaded)
        runnable.signals.error.connect(self._on_error)
        # Referência viva: sem isso o Qt pode descartar o trabalho antes de rodar.
        self._runnable = runnable
        QThreadPool.globalInstance().start(runnable)

    def _on_progress(self, pct: float, text: str) -> None:
        self.progress_bar.setValue(int(pct))
        self.status_lbl.setText(text)

    def _on_downloaded(self, path: Path) -> None:
        try:
            updater.apply_update_windows(path, sys.executable)
        except Exception as exc:
            self._on_error(exc)
            return

        self.progress_bar.setValue(100)
        self.status_lbl.setText("Atualização pronta! Reiniciando o app…")
        QTimer.singleShot(900, self._finish_update)

    def _finish_update(self) -> None:
        self.accept()
        QApplication.quit()

    def _on_error(self, exc: object) -> None:
        self.install_btn.setEnabled(True)
        self.later_btn.setEnabled(True)
        self.status_lbl.setText(f"Erro: {exc}")


# ---------------------------------------------------------------------------
# Janela principal
# ---------------------------------------------------------------------------


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = core.Settings()
        self.db = core.Database()
        self.pool = QThreadPool.globalInstance()

        self._cancel_event: threading.Event | None = None
        self._busy = False
        self._queue_urls: list[str] = []
        self._queue_statuses: list[str] = []
        self._history_records: list[dict] = []
        self._combos: list[ComboBox] = []

        self.setWindowTitle(f"{core.APP_NAME}  v{core.APP_VERSION}")
        self.setMinimumSize(980, 660)
        self.resize(1120, 760)
        self.setWindowIcon(make_app_icon())

        self._build_ui()
        self._apply_theme(self.settings.get("theme", "dark"))
        hints = QApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self._on_system_scheme_changed)
        self._refresh_history()

        if self.settings.get("auto_update_check", True) and core.GITHUB_REPO:
            self._check_updates(silent=True)

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_header())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._build_nav_rail())

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_download_page())
        self.stack.addWidget(self._build_history_page())
        self.stack.addWidget(self._build_log_page())
        body.addWidget(self.stack, 1)

        outer.addLayout(body, 1)

    def _build_header(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("HeaderBar")
        bar.setFixedHeight(70)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(22, 12, 20, 12)
        layout.setSpacing(12)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(make_app_icon().pixmap(34, 34))
        layout.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(1)
        title_lbl = QLabel(core.APP_NAME)
        font = QFont()
        font.setPointSize(11)
        font.setBold(True)
        title_lbl.setFont(font)
        title_col.addWidget(title_lbl)
        subtitle_lbl = QLabel("Vídeos, áudios e playlists do YouTube")
        subtitle_lbl.setObjectName("PageSubtitle")
        title_col.addWidget(subtitle_lbl)
        layout.addLayout(title_col)

        ver_lbl = QLabel(f"v{core.APP_VERSION}")
        ver_lbl.setObjectName("VersionChip")
        ver_lbl.setFixedHeight(24)
        layout.addWidget(ver_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        layout.addStretch()

        self.theme_btn = QPushButton("Tema")
        self.theme_btn.setMenu(self._build_theme_menu())
        layout.addWidget(self.theme_btn)

        self.update_btn = QPushButton("Verificar atualizações")
        self.update_btn.clicked.connect(lambda: self._check_updates(silent=False))
        layout.addWidget(self.update_btn)

        return bar

    def _build_nav_rail(self) -> QWidget:
        rail = QFrame()
        rail.setObjectName("NavRail")
        rail.setFixedWidth(198)
        layout = QVBoxLayout(rail)
        layout.setContentsMargins(14, 18, 14, 16)
        layout.setSpacing(6)

        caption = QLabel("NAVEGAÇÃO")
        caption.setObjectName("CardTitle")
        layout.addWidget(caption)
        layout.addSpacing(6)

        self.nav_buttons: list[QPushButton] = []
        for idx, label in enumerate(("Baixar", "Histórico", "Log")):
            btn = QPushButton(label)
            btn.setObjectName("NavBtn")
            btn.setProperty("active", idx == 0)
            btn.clicked.connect(lambda _=False, i=idx: self._switch_page(i))
            layout.addWidget(btn)
            self.nav_buttons.append(btn)

        layout.addStretch()

        divider = QFrame()
        divider.setObjectName("Divider")
        divider.setFixedHeight(1)
        layout.addWidget(divider)
        layout.addSpacing(8)

        self.status_summary = QLabel("Pronto")
        self.status_summary.setObjectName("StatusPill")
        self.status_summary.setWordWrap(True)
        layout.addWidget(self.status_summary)
        return rail

    def _build_download_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(26, 22, 26, 26)
        layout.setSpacing(16)

        layout.addWidget(
            page_heading(
                "Baixar",
                "Cole um link de vídeo ou de playlist e escolha o formato.",
            )
        )

        # 1. Link do vídeo
        url_card = SectionCard("Link do vídeo")
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("https://www.youtube.com/watch?v=...")
        self.url_edit.returnPressed.connect(self._start_analyze)
        url_card.body.addWidget(self.url_edit)

        url_btns = QHBoxLayout()
        paste_btn = QPushButton("Colar")
        paste_btn.clicked.connect(self._paste_url)
        url_btns.addWidget(paste_btn)

        self.analyze_btn = QPushButton("Analisar")
        self.analyze_btn.setObjectName("TonalBtn")
        self.analyze_btn.clicked.connect(self._start_analyze)
        url_btns.addWidget(self.analyze_btn, 1)

        formats_btn = QPushButton("Listar formatos")
        formats_btn.clicked.connect(self._start_list_formats)
        url_btns.addWidget(formats_btn)
        url_card.body.addLayout(url_btns)
        layout.addWidget(url_card)

        # 2. Preview do vídeo (oculto até analisar)
        self.info_card = SectionCard("Vídeo")
        self.info_card.setVisible(False)
        info_row = QHBoxLayout()
        info_row.setSpacing(14)
        self.thumb_lbl = QLabel()
        self.thumb_lbl.setFixedSize(168, 94)
        self.thumb_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info_row.addWidget(self.thumb_lbl)

        info_col = QVBoxLayout()
        self.info_title = QLabel("")
        tfont = QFont()
        tfont.setPointSize(11)
        tfont.setBold(True)
        self.info_title.setFont(tfont)
        self.info_title.setWordWrap(True)
        info_col.addWidget(self.info_title)

        self.info_meta = QLabel("")
        self.info_meta.setObjectName("MutedText")
        info_col.addWidget(self.info_meta)
        info_col.addStretch()
        info_row.addLayout(info_col, 1)
        self.info_card.body.addLayout(info_row)
        layout.addWidget(self.info_card)

        # 3. Formato & Opções
        opts_card = SectionCard("Formato e destino")
        seg_row = QHBoxLayout()
        self.fmt_group = QButtonGroup(self)
        self.btn_mp4 = QPushButton("Vídeo MP4")
        self.btn_mp4.setObjectName("SegBtn")
        self.btn_mp4.setCheckable(True)
        self.btn_m4a = QPushButton("Áudio M4A")
        self.btn_m4a.setObjectName("SegBtn")
        self.btn_m4a.setCheckable(True)
        self.btn_mp3 = QPushButton("Áudio MP3")
        self.btn_mp3.setObjectName("SegBtn")
        self.btn_mp3.setCheckable(True)
        self.fmt_group.addButton(self.btn_mp4)
        self.fmt_group.addButton(self.btn_m4a)
        self.fmt_group.addButton(self.btn_mp3)
        saved_fmt = self.settings.get("format", "mp4")
        self.btn_mp4.setChecked(saved_fmt not in ("mp3", "m4a"))
        self.btn_m4a.setChecked(saved_fmt == "m4a")
        self.btn_mp3.setChecked(saved_fmt == "mp3")
        self.btn_mp4.clicked.connect(self._on_format_changed)
        self.btn_m4a.clicked.connect(self._on_format_changed)
        self.btn_mp3.clicked.connect(self._on_format_changed)
        seg_row.addWidget(self.btn_mp4, 1)
        seg_row.addWidget(self.btn_m4a, 1)
        seg_row.addWidget(self.btn_mp3, 1)
        opts_card.body.addLayout(seg_row)

        combo_row = QHBoxLayout()
        self.quality_lbl = QLabel("Qualidade:")
        combo_row.addWidget(self.quality_lbl)
        self.quality_combo = ComboBox()
        self._combos.append(self.quality_combo)
        self.quality_combo.addItems(core.QUALITIES)
        self.quality_combo.setCurrentText(self.settings.get("quality", "best"))
        self.quality_combo.currentTextChanged.connect(
            lambda v: self.settings.set("quality", v)
        )
        combo_row.addWidget(self.quality_combo, 1)

        self.bitrate_lbl = QLabel("Bitrate (kbps):")
        combo_row.addWidget(self.bitrate_lbl)
        self.bitrate_combo = ComboBox()
        self._combos.append(self.bitrate_combo)
        self.bitrate_combo.addItems(core.BITRATES)
        self.bitrate_combo.setCurrentText(self.settings.get("mp3_bitrate", "192"))
        self.bitrate_combo.currentTextChanged.connect(
            lambda v: self.settings.set("mp3_bitrate", v)
        )
        combo_row.addWidget(self.bitrate_combo, 1)
        opts_card.body.addLayout(combo_row)

        dir_row = QHBoxLayout()
        default_dir = self.settings.get("last_out_dir") or str(core.default_download_dir())
        self.out_dir_edit = QLineEdit(default_dir)
        self.out_dir_edit.setReadOnly(True)
        dir_row.addWidget(self.out_dir_edit, 1)
        pick_dir_btn = QPushButton("Pasta…")
        pick_dir_btn.clicked.connect(self._choose_out_dir)
        dir_row.addWidget(pick_dir_btn)
        open_dir_btn = QPushButton("Abrir")
        open_dir_btn.clicked.connect(lambda: core.open_path(self.out_dir_edit.text()))
        dir_row.addWidget(open_dir_btn)
        opts_card.body.addLayout(dir_row)

        extra_row = QHBoxLayout()
        self.compat_check = QCheckBox("Modo compatibilidade (evita erros 403/formato)")
        self.compat_check.setChecked(bool(self.settings.get("compat_mode", True)))
        self.compat_check.toggled.connect(lambda v: self.settings.set("compat_mode", v))
        extra_row.addWidget(self.compat_check)
        extra_row.addStretch()
        cookies_btn = QPushButton("Cookies…")
        cookies_btn.clicked.connect(self._choose_cookies)
        extra_row.addWidget(cookies_btn)
        opts_card.body.addLayout(extra_row)

        layout.addWidget(opts_card)
        self._on_format_changed()

        # 4. Ação e Progresso
        dl_card = SectionCard("Download")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setVisible(False)
        dl_card.body.addWidget(self.progress_bar)

        self.progress_lbl = QLabel("")
        self.progress_lbl.setObjectName("MutedText")
        self.progress_lbl.setVisible(False)
        dl_card.body.addWidget(self.progress_lbl)

        act_row = QHBoxLayout()
        self.dl_btn = QPushButton("Baixar agora")
        self.dl_btn.setObjectName("PrimaryBtn")
        self.dl_btn.clicked.connect(self._start_download)
        act_row.addWidget(self.dl_btn, 2)

        self.add_queue_btn = QPushButton("Adicionar à fila")
        self.add_queue_btn.clicked.connect(self._add_to_queue)
        act_row.addWidget(self.add_queue_btn, 1)

        self.cancel_btn = QPushButton("Cancelar")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._cancel_download)
        act_row.addWidget(self.cancel_btn)
        dl_card.body.addLayout(act_row)
        layout.addWidget(dl_card)

        # 5. Fila
        run_q_btn = QPushButton("Baixar fila")
        run_q_btn.setObjectName("TonalBtn")
        run_q_btn.clicked.connect(self._start_queue)
        self.queue_card = SectionCard("Fila de downloads", trailing=run_q_btn)
        self.queue_card.setVisible(False)
        self.queue_list = QListWidget()
        self.queue_list.setMaximumHeight(200)
        self.queue_card.body.addWidget(self.queue_list)

        q_actions = QHBoxLayout()
        q_actions.addStretch()
        rm_q_btn = QPushButton("Remover selecionado")
        rm_q_btn.clicked.connect(self._remove_queue_item)
        q_actions.addWidget(rm_q_btn)
        clr_q_btn = QPushButton("Limpar fila")
        clr_q_btn.clicked.connect(self._clear_queue)
        q_actions.addWidget(clr_q_btn)
        self.queue_card.body.addLayout(q_actions)
        layout.addWidget(self.queue_card)

        layout.addStretch()
        scroll.setWidget(container)
        return scroll

    def _build_history_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(14)

        layout.addWidget(
            page_heading("Histórico", "Tudo o que você já baixou fica registrado aqui.")
        )

        top = QHBoxLayout()
        self.history_search = QLineEdit()
        self.history_search.setPlaceholderText("Buscar no histórico por título ou canal…")
        self.history_search.textChanged.connect(self._render_history)
        top.addWidget(self.history_search, 1)

        clr_btn = QPushButton("Limpar histórico")
        clr_btn.clicked.connect(self._clear_history)
        top.addWidget(clr_btn)
        layout.addLayout(top)

        self.history_table = QTableWidget(0, 4)
        self.history_table.setHorizontalHeaderLabels(["Título", "Canal", "Duração", "Data"])
        header = self.history_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.verticalHeader().setDefaultSectionSize(42)
        self.history_table.setShowGrid(False)
        self.history_table.setAlternatingRowColors(False)
        self.history_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.history_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.history_table.doubleClicked.connect(self._open_history_file)
        layout.addWidget(self.history_table, 1)

        btns = QHBoxLayout()
        for label, slot in (
            ("Abrir arquivo", self._open_history_file),
            ("Abrir pasta", self._open_history_folder),
            ("Copiar URL", self._copy_history_url),
            ("Remover", self._delete_history_item),
        ):
            b = QPushButton(label)
            b.clicked.connect(slot)
            btns.addWidget(b)
        btns.addStretch()
        layout.addLayout(btns)
        return page

    def _build_log_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(12)

        layout.addWidget(
            page_heading("Log", "Detalhes técnicos de cada download, em tempo real.")
        )

        top = QHBoxLayout()
        lbl = QLabel("REGISTRO DE EXECUÇÃO")
        lbl.setObjectName("CardTitle")
        top.addWidget(lbl)
        top.addStretch()
        clr = QPushButton("Limpar")
        clr.clicked.connect(lambda: self.log_box.clear())
        top.addWidget(clr)
        layout.addLayout(top)

        self.log_box = QPlainTextEdit()
        self.log_box.setObjectName("LogBox")
        self.log_box.setReadOnly(True)
        layout.addWidget(self.log_box, 1)
        return page

    # ------------------------------------------------------------------ Tema e navegação

    def _switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setProperty("active", i == index)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if index == 1:
            self._refresh_history()

    def _build_theme_menu(self) -> QMenu:
        menu = QMenu(self)

        appearance_menu = menu.addMenu("Aparência")
        self._appearance_actions: dict[str, QAction] = {}
        self._appearance_group = QActionGroup(self)
        self._appearance_group.setExclusive(True)
        for key, label in APPEARANCES:
            act = QAction(label, self)
            act.setCheckable(True)
            act.triggered.connect(lambda _=False, k=key: self._apply_theme(k))
            self._appearance_group.addAction(act)
            appearance_menu.addAction(act)
            self._appearance_actions[key] = act

        accent_menu = menu.addMenu("Cor de destaque")
        self._accent_actions: dict[str, QAction] = {}
        self._accent_group = QActionGroup(self)
        self._accent_group.setExclusive(True)
        for key, label in (("", "Padrão do tema"),) + ACCENTS:
            act = QAction(label, self)
            act.setCheckable(True)
            if key:
                act.setIcon(self._swatch_icon(key))
            act.triggered.connect(lambda _=False, k=key: self._set_accent(k))
            self._accent_group.addAction(act)
            accent_menu.addAction(act)
            self._accent_actions[key] = act

        return menu

    @staticmethod
    def _swatch_icon(hex_color: str) -> QIcon:
        pix = QPixmap(16, 16)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(hex_color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(1, 1, 14, 14)
        painter.end()
        return QIcon(pix)

    def _set_accent(self, hex_color: str) -> None:
        self.settings.set("accent", hex_color)
        self._apply_theme(self.settings.get("theme", "dark"))

    def _apply_theme(self, name: str) -> None:
        if name not in {key for key, _ in APPEARANCES}:
            name = "dark"
        self.settings.set("theme", name)
        resolved = system_theme_name() if name == "system" else name
        accent = self.settings.get("accent", "") or ""
        theme = theme_with_accent(THEMES[resolved], accent)
        self._current_theme = theme
        self.setStyleSheet(build_stylesheet(theme))
        self.thumb_lbl.setStyleSheet(
            f"border-radius: 12px; background-color: {theme['surface_alt']};"
            f" border: 1px solid {theme['border']};"
        )
        for combo in self._combos:
            combo.set_chevron_color(theme["muted"])

        label = dict(APPEARANCES)[name]
        accent_label = next((lbl for lbl, hex_value in ACCENTS if hex_value.lower() == accent.lower()), "")
        self.theme_btn.setText(f"Tema: {label}" + (f" • {accent_label}" if accent_label else ""))
        self.theme_btn.setIcon(self._swatch_icon(theme["accent"]))
        for key, act in self._appearance_actions.items():
            act.setChecked(key == name)
        for key, act in self._accent_actions.items():
            act.setChecked(key.lower() == accent.lower())
        self._render_queue()

    def _on_system_scheme_changed(self, _scheme) -> None:
        if self.settings.get("theme", "dark") == "system":
            self._apply_theme("system")

    def _on_format_changed(self) -> None:
        is_mp3 = self.btn_mp3.isChecked()
        is_m4a = self.btn_m4a.isChecked()
        fmt = "mp3" if is_mp3 else ("m4a" if is_m4a else "mp4")
        self.settings.set("format", fmt)
        self.quality_lbl.setVisible(fmt == "mp4")
        self.quality_combo.setVisible(fmt == "mp4")
        self.bitrate_lbl.setVisible(fmt == "mp3")
        self.bitrate_combo.setVisible(fmt == "mp3")

    # ------------------------------------------------------------------ Ações

    def _paste_url(self) -> None:
        text = QApplication.clipboard().text().strip()
        if not text:
            self._set_status("Área de transferência vazia.")
            return
        self.url_edit.setText(text)

    def _choose_out_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Escolher pasta de destino", self.out_dir_edit.text())
        if chosen:
            self.out_dir_edit.setText(chosen)
            self.settings.set("last_out_dir", chosen)

    def _choose_cookies(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Selecionar cookies.txt", "", "Textos (*.txt);;Todos (*.*)")
        if path:
            self.settings.set("cookies_file", path)
            self._set_status(f"Cookies: {Path(path).name}")

    def _options(self) -> dict:
        out_dir = self.out_dir_edit.text().strip() or str(core.default_download_dir())
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        fmt = "mp3" if self.btn_mp3.isChecked() else ("m4a" if self.btn_m4a.isChecked() else "mp4")
        return {
            "fmt": fmt,
            "quality": self.quality_combo.currentText(),
            "bitrate": self.bitrate_combo.currentText(),
            "out_dir": out_dir,
            "cookies_file": self.settings.get("cookies_file", ""),
            "compat_mode": self.compat_check.isChecked(),
        }

    def _set_busy(self, busy: bool, status: str = "Pronto") -> None:
        self._busy = busy
        self.dl_btn.setEnabled(not busy)
        self.add_queue_btn.setEnabled(not busy)
        self.cancel_btn.setVisible(busy)
        self.progress_bar.setVisible(busy)
        self.progress_lbl.setVisible(busy)
        if not busy:
            self.progress_bar.setValue(0)
        self._set_status(status)

    def _set_status(self, text: str) -> None:
        self.status_summary.setText(text)

    def _append_log(self, text: str) -> None:
        self.log_box.appendPlainText(text)

    # ------------------------------------------------------------------ Analisar / Formatos

    def _start_analyze(self) -> None:
        url = self.url_edit.text().strip()
        if not core._is_probably_url(url):
            QMessageBox.warning(self, "Link inválido", "Informe uma URL válida do YouTube.")
            return
        self.analyze_btn.setEnabled(False)
        self.analyze_btn.setText("Analisando…")
        cookies = self.settings.get("cookies_file", "")
        compat = self.compat_check.isChecked()

        def job(_signals: _WorkerSignals):
            info = core.analyze_video(url, cookies, compat)
            thumb_bytes = b""
            if info.get("thumbnail"):
                try:
                    req = urllib.request.Request(info["thumbnail"], headers={"User-Agent": core.USER_AGENT})
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        thumb_bytes = resp.read()
                except Exception:
                    pass
            return info, thumb_bytes

        runnable = _TaskRunnable(job)
        runnable.signals.finished.connect(self._on_analyzed)
        runnable.signals.error.connect(self._on_analyze_error)
        self.pool.start(runnable)

    def _on_analyzed(self, payload: tuple[dict, bytes]) -> None:
        self.analyze_btn.setEnabled(True)
        self.analyze_btn.setText("Analisar")
        info, thumb_bytes = payload
        self.info_title.setText(info["title"])
        dur = core.format_duration(info["duration"])
        size = core.format_bytes(info["filesize"])
        meta = f"{info['uploader']}  •  {dur}" + (f"  •  ~{size}" if size else "")
        self.info_meta.setText(meta)
        if thumb_bytes:
            pix = QPixmap()
            pix.loadFromData(thumb_bytes)
            self.thumb_lbl.setPixmap(
                pix.scaled(160, 90, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            )
        self.info_card.setVisible(True)

    def _on_analyze_error(self, exc: object) -> None:
        self.analyze_btn.setEnabled(True)
        self.analyze_btn.setText("Analisar")
        QMessageBox.warning(self, "Erro ao analisar", str(exc))

    def _start_list_formats(self) -> None:
        url = self.url_edit.text().strip()
        if not core._is_probably_url(url):
            QMessageBox.warning(self, "Link inválido", "Informe uma URL válida do YouTube.")
            return
        self._switch_page(2)
        self._append_log("Listando formatos…")
        cookies = self.settings.get("cookies_file", "")
        compat = self.compat_check.isChecked()

        runnable = _TaskRunnable(lambda _s: core.list_formats(url, cookies, compat))
        runnable.signals.finished.connect(lambda lines: self._append_log("\n".join(lines)))
        runnable.signals.error.connect(lambda e: self._append_log(f"Erro: {e}"))
        self.pool.start(runnable)

    # ------------------------------------------------------------------ Download único e Fila

    def _start_download(self) -> None:
        if self._busy:
            return
        url = self.url_edit.text().strip()
        if not core._is_probably_url(url):
            QMessageBox.warning(self, "Link inválido", "Informe uma URL válida do YouTube.")
            return
        if core.is_playlist_url(url):
            self._load_playlist_to_queue(url)
            return

        opts = self._options()
        self._cancel_event = threading.Event()
        self._set_busy(True, "Baixando…")
        self.log_box.clear()

        def job(signals: _WorkerSignals):
            return core.download_one(
                url,
                opts,
                cancel=self._cancel_event,
                on_progress=lambda pct, txt: signals.progress.emit(pct, txt),
                on_log=lambda txt: signals.log.emit(txt),
            )

        runnable = _TaskRunnable(job)
        runnable.signals.progress.connect(self._on_progress)
        runnable.signals.log.connect(self._append_log)
        runnable.signals.finished.connect(self._on_download_done)
        runnable.signals.error.connect(self._on_download_error)
        self.pool.start(runnable)

    def _on_progress(self, pct: float, text: str) -> None:
        self.progress_bar.setValue(int(pct))
        self.progress_lbl.setText(text)
        self._set_status(text)

    def _on_download_done(self, result: dict) -> None:
        self.db.add_to_history(
            result["title"],
            result["url"],
            result["video_path"],
            result["thumbnail_path"],
            result["duration"],
            result["uploader"],
        )
        self._set_busy(False, "Concluído!")
        self._refresh_history()
        QMessageBox.information(self, "Concluído", f"Salvo:\n{result['video_path']}")

    def _on_download_error(self, exc: object) -> None:
        if isinstance(exc, core.DownloadCancelled):
            self._set_busy(False, "Cancelado.")
            return
        self._append_log(traceback.format_exc())
        self._set_busy(False, "Falhou.")
        QMessageBox.critical(self, "Erro no download", str(exc))

    def _cancel_download(self) -> None:
        if self._cancel_event is not None:
            self._cancel_event.set()
            self._set_status("Cancelando…")

    def _add_to_queue(self) -> None:
        url = self.url_edit.text().strip()
        if not core._is_probably_url(url):
            QMessageBox.warning(self, "Link inválido", "Informe uma URL válida do YouTube.")
            return
        if core.is_playlist_url(url):
            self._load_playlist_to_queue(url)
            return
        if url in self._queue_urls:
            return
        self._queue_urls.append(url)
        self._queue_statuses.append("Na fila")
        self._render_queue()

    def _load_playlist_to_queue(self, url: str) -> None:
        self._set_status("Carregando playlist…")
        self.add_queue_btn.setEnabled(False)
        cookies = self.settings.get("cookies_file", "")
        compat = self.compat_check.isChecked()

        runnable = _TaskRunnable(
            lambda _s: core.extract_playlist_items(url, cookies, compat)
        )
        runnable.signals.finished.connect(self._on_playlist_loaded)
        runnable.signals.error.connect(self._on_playlist_error)
        self.pool.start(runnable)

    def _on_playlist_loaded(self, data: dict) -> None:
        self.add_queue_btn.setEnabled(not self._busy)
        items = data.get("items") or []
        if not items:
            self._set_status("Playlist vazia.")
            QMessageBox.information(self, "Playlist", "Nenhum vídeo encontrado nesta playlist.")
            return

        dlg = QDialog(self)
        dlg.setWindowTitle("Confirmar playlist")
        dlg.setMinimumWidth(420)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(12)

        lay.addWidget(QLabel(f"<b>{data.get('title', 'Playlist')}</b>"))
        lay.addWidget(QLabel(f"{len(items)} vídeo(s) encontrado(s). Escolha o formato para baixar todos:"))

        fmt_box = QComboBox()
        fmt_box.addItems(["MP4 (Vídeo)", "M4A (Áudio)", "MP3 (Áudio)"])
        current_fmt = "MP3 (Áudio)" if self.btn_mp3.isChecked() else ("M4A (Áudio)" if self.btn_m4a.isChecked() else "MP4 (Vídeo)")
        fmt_box.setCurrentText(current_fmt)
        lay.addWidget(fmt_box)

        btns = QHBoxLayout()
        btns.addStretch()
        cancel_b = QPushButton("Cancelar")
        cancel_b.clicked.connect(dlg.reject)
        btns.addWidget(cancel_b)
        ok_b = QPushButton("Adicionar e baixar")
        ok_b.setObjectName("PrimaryBtn")
        ok_b.clicked.connect(dlg.accept)
        btns.addWidget(ok_b)
        lay.addLayout(btns)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            self._set_status("Pronto")
            return

        chosen = fmt_box.currentText()
        if chosen.startswith("M4A"):
            self.btn_m4a.setChecked(True)
        elif chosen.startswith("MP3"):
            self.btn_mp3.setChecked(True)
        else:
            self.btn_mp4.setChecked(True)
        self._on_format_changed()

        for entry in items:
            v_url = entry["url"]
            if v_url not in self._queue_urls:
                self._queue_urls.append(v_url)
                self._queue_statuses.append("Na fila")
        self._render_queue()
        self._start_queue()

    def _on_playlist_error(self, exc: object) -> None:
        self.add_queue_btn.setEnabled(not self._busy)
        self._set_status("Erro ao ler playlist.")
        QMessageBox.warning(self, "Erro na playlist", str(exc))

    def _render_queue(self) -> None:
        self.queue_list.clear()
        self.queue_card.setVisible(bool(self._queue_urls))
        theme = getattr(self, "_current_theme", THEMES["dark"])
        for url, status in zip(self._queue_urls, self._queue_statuses):
            item = QListWidgetItem()
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(8, 4, 8, 4)
            lbl = QLabel(url)
            lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            h.addWidget(lbl)
            h.addWidget(make_status_chip(status, theme))
            item.setSizeHint(row.sizeHint())
            self.queue_list.addItem(item)
            self.queue_list.setItemWidget(item, row)

    def _remove_queue_item(self) -> None:
        idx = self.queue_list.currentRow()
        if 0 <= idx < len(self._queue_urls) and not self._busy:
            self._queue_urls.pop(idx)
            self._queue_statuses.pop(idx)
            self._render_queue()

    def _clear_queue(self) -> None:
        if not self._busy:
            self._queue_urls.clear()
            self._queue_statuses.clear()
            self._render_queue()

    def _start_queue(self) -> None:
        if self._busy or not self._queue_urls:
            return
        opts = self._options()
        urls = list(self._queue_urls)
        self._cancel_event = threading.Event()
        self._set_busy(True, "Baixando fila…")

        def job(signals: _WorkerSignals):
            return core.download_queue(
                urls,
                opts,
                cancel=self._cancel_event,
                on_progress=lambda pct, txt: signals.progress.emit(pct, txt),
                on_log=lambda txt: signals.log.emit(txt),
                on_item=lambda idx, st: signals.item_status.emit(idx, st),
            )

        runnable = _TaskRunnable(job)
        runnable.signals.progress.connect(self._on_progress)
        runnable.signals.log.connect(self._append_log)
        runnable.signals.item_status.connect(self._on_queue_item_status)
        runnable.signals.finished.connect(self._on_queue_done)
        runnable.signals.error.connect(self._on_download_error)
        self.pool.start(runnable)

    def _on_queue_item_status(self, index_1based: int, status: str) -> None:
        idx = index_1based - 1
        if 0 <= idx < len(self._queue_statuses):
            self._queue_statuses[idx] = status
            self._render_queue()

    def _on_queue_done(self, failed: int) -> None:
        self._set_busy(False, "Fila concluída" if failed == 0 else f"Fila concluída ({failed} falha(s))")
        self._refresh_history()

    # ------------------------------------------------------------------ Histórico

    def _refresh_history(self) -> None:
        self._history_records = self.db.get_history()
        self._render_history()

    def _render_history(self) -> None:
        query = self.history_search.text().strip().lower()
        filtered = [
            r
            for r in self._history_records
            if not query or query in r["title"].lower() or query in r["uploader"].lower()
        ]
        self.history_table.setRowCount(len(filtered))
        for row_idx, rec in enumerate(filtered):
            self.history_table.setItem(row_idx, 0, QTableWidgetItem(rec["title"]))
            self.history_table.setItem(row_idx, 1, QTableWidgetItem(rec["uploader"]))
            self.history_table.setItem(row_idx, 2, QTableWidgetItem(core.format_duration(rec["duration"])))
            self.history_table.setItem(row_idx, 3, QTableWidgetItem(rec["download_date"][:16].replace("T", " ")))
            self.history_table.item(row_idx, 0).setData(Qt.ItemDataRole.UserRole, rec)

    def _selected_history(self) -> dict | None:
        row = self.history_table.currentRow()
        if row < 0:
            return None
        item = self.history_table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _open_history_file(self) -> None:
        rec = self._selected_history()
        if rec and rec.get("video_path") and Path(rec["video_path"]).exists():
            core.open_path(rec["video_path"])

    def _open_history_folder(self) -> None:
        rec = self._selected_history()
        if rec and rec.get("video_path"):
            core.open_path(str(Path(rec["video_path"]).parent))

    def _copy_history_url(self) -> None:
        rec = self._selected_history()
        if rec and rec.get("url"):
            QApplication.clipboard().setText(rec["url"])
            self._set_status("URL copiada.")

    def _delete_history_item(self) -> None:
        rec = self._selected_history()
        if rec:
            self.db.delete_from_history(rec["id"])
            self._refresh_history()

    def _clear_history(self) -> None:
        if QMessageBox.question(self, "Limpar histórico", "Remover todos os registros?") == QMessageBox.StandardButton.Yes:
            self.db.clear_history()
            self._refresh_history()

    # ------------------------------------------------------------------ Atualizações

    def _check_updates(self, silent: bool) -> None:
        if not core.GITHUB_REPO:
            if not silent:
                QMessageBox.information(
                    self,
                    "Atualizações",
                    "Configure GITHUB_REPO em core.py para ativar atualizações automáticas.",
                )
            return
        # A checagem automática reaproveita o resultado salvo por até 3 h e a
        # manual é condicional (304 não gasta o limite do GitHub).
        max_age = updater.CACHE_MAX_AGE_AUTO if silent else 0.0
        runnable = _TaskRunnable(
            lambda _s: updater.check_for_update(
                core.GITHUB_REPO, core.APP_VERSION, max_age=max_age
            )
        )
        runnable.signals.finished.connect(
            lambda info: self._on_update_result(info, silent)
        )
        runnable.signals.error.connect(
            lambda e: None if silent else QMessageBox.warning(self, "Atualizações", str(e))
        )
        self.pool.start(runnable)

    def _on_update_result(self, info: updater.ReleaseInfo | None, silent: bool) -> None:
        if info is not None:
            UpdateDialog(self, info).exec()
        elif not silent:
            QMessageBox.information(self, "Atualizações", f"Você já está na versão mais recente (v{core.APP_VERSION}).")


def run_app() -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    settings = core.Settings()
    accent = settings.get("accent", "") or THEMES["dark"]["accent"]
    holder: dict[str, object] = {}

    def show_main() -> None:
        win = MainWindow()
        holder["win"] = win
        win.show()
        win.raise_()
        win.activateWindow()

    # Introdução animada com a música; se algo falhar, abre direto o app.
    try:
        intro = IntroWindow(accent=accent)
    except Exception:
        show_main()
    else:
        holder["intro"] = intro
        intro.finished.connect(show_main)
        intro.show()
        intro.raise_()
        intro.activateWindow()

    sys.exit(app.exec())
