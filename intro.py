"""Introdução animada do desktop — a mesma do app mobile.

Tela escura com halo na cor de destaque, anéis pulsando, logo com brilho,
a música "Flower In A Hurricane" em volume baixo, uma explosão no primeiro
drop (0:33) e só então a janela principal aparece.

Se a música não puder ser baixada/tocada, o app abre normalmente.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

try:  # QtMultimedia vem junto com o PySide6, mas pode faltar em instalações mínimas.
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimedia import QMediaPlayer as _MediaPlayer

except Exception:  # pragma: no cover - sem áudio o app abre normalmente
    QAudioOutput = None  # type: ignore[assignment]
    QMediaPlayer = None  # type: ignore[assignment]
    _MediaPlayer = None  # type: ignore[assignment]

from yt_dlp import YoutubeDL

import core

# Música da introdução (YouTube Music).
INTRO_VIDEO_ID = "JWxoRY7AFSw"
INTRO_SONG_TITLE = "Flower In A Hurricane"

# Duração da introdução no computador: um minuto até o app abrir.
INTRO_TOTAL_MS = 60_000

# Animação do drop (flash, ondas e logo estourando).
INTRO_BURST_MS = 2_400

# O drop começa no fim do minuto, para a animação terminar junto com a intro.
INTRO_DROP_MS = INTRO_TOTAL_MS - INTRO_BURST_MS

# Volume da música durante a introdução.
INTRO_VOLUME = 0.32

_SKIP_AFTER_MS = 1200
_FALLBACK_MS = 45_000
_BURST_MS = INTRO_BURST_MS
_PULSE_MS = 2600
_TICK_MS = 16

_BG = QColor("#0B0E13")


# ---------------------------------------------------------------------------
# Música (baixada uma vez e reaproveitada)
# ---------------------------------------------------------------------------


def intro_audio_file() -> Path:
    """Caminho da música da intro, baixando-a na primeira vez."""
    folder = core.app_data_dir() / "intro"
    folder.mkdir(parents=True, exist_ok=True)
    cached = folder / f"intro-{INTRO_VIDEO_ID}.m4a"
    if cached.exists() and cached.stat().st_size > 200_000:
        return cached

    # Baixa o áudio puro (m4a) sem pós-processamento: não depende de FFmpeg.
    opts = core.base_ydl_opts(compat_mode=False)
    opts.update(
        {
            "outtmpl": str(folder / "%(title)s [%(id)s].%(ext)s"),
            "noplaylist": True,
            "format": "bestaudio[ext=m4a]/bestaudio/best",
        }
    )
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(
            f"https://www.youtube.com/watch?v={INTRO_VIDEO_ID}", download=True
        )

    requested = (info or {}).get("requested_downloads") or [{}]
    downloaded = Path(requested[0].get("filepath") or "")
    if not downloaded.is_file():
        candidates = sorted(folder.glob(f"*{INTRO_VIDEO_ID}*"), key=lambda p: p.stat().st_size)
        downloaded = candidates[-1] if candidates else downloaded
    if not downloaded.is_file() or downloaded.stat().st_size < 200_000:
        raise RuntimeError("Música da introdução indisponível.")

    if downloaded != cached:
        try:
            downloaded.replace(cached)
        except OSError:
            return downloaded
    return cached


class _AudioLoader(QObject):
    """Baixa a música em segundo plano sem travar a animação."""

    done = Signal(str)
    failed = Signal(str)

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            path = intro_audio_file()
        except Exception as exc:  # rede, yt-dlp, FFmpeg…
            self.failed.emit(str(exc))
            return
        self.done.emit(str(path))


# ---------------------------------------------------------------------------
# Janela de introdução
# ---------------------------------------------------------------------------


class IntroWindow(QWidget):
    finished = Signal()

    def __init__(self, accent: str = "#E03131", parent=None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(620, 700)
        self.setWindowTitle("YT Downloader")

        self._accent = QColor(accent)
        if not self._accent.isValid():
            self._accent = QColor("#E03131")

        self._player = None
        self._output = None
        self._loader: _AudioLoader | None = None
        self._fade: QPropertyAnimation | None = None
        self._drop_timer: QTimer | None = None

        self._t0 = time.monotonic()
        self._dropped = False
        self._released = False
        self._burst_start: float | None = None
        self._burst = 0.0
        self._elastic = QEasingCurve(QEasingCurve.Type.OutElastic)
        self._ease_out = QEasingCurve(QEasingCurve.Type.OutCubic)

        self.skip_btn = QPushButton("Pular introdução", self)
        self.skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip_btn.setStyleSheet(
            "QPushButton { background: transparent; border: none;"
            " color: rgba(255, 255, 255, 166); font-family: 'Segoe UI';"
            " font-size: 12px; }"
            "QPushButton:hover { color: rgba(255, 255, 255, 238); }"
        )
        self.skip_btn.setGeometry((620 - 220) // 2, 700 - 68, 220, 38)
        self.skip_btn.clicked.connect(self._skip)
        self.skip_btn.hide()

        self._anim = QTimer(self)
        self._anim.setInterval(_TICK_MS)
        self._anim.timeout.connect(self._tick)
        self._anim.start()

        QTimer.singleShot(_SKIP_AFTER_MS, self._show_skip)
        QTimer.singleShot(_FALLBACK_MS, self._on_fallback)

        self._center_on_screen()
        self._start_audio()

    # --------------------------------------------------------------- posição

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        self.move(geo.center() - self.rect().center())

    def _show_skip(self) -> None:
        if not self._released:
            self.skip_btn.show()

    def _on_fallback(self) -> None:
        # Música demorou demais para carregar: entra direto no app.
        if self._released or self._player is not None:
            return
        if not self._dropped:
            self._release()

    # ------------------------------------------------------------------ áudio

    def _start_audio(self) -> None:
        self._loader = _AudioLoader()
        self._loader.done.connect(self._on_audio_ready)
        self._loader.failed.connect(lambda _msg: self._on_fallback())
        self._loader.start()

    def _on_audio_ready(self, path: str) -> None:
        if self._released or QMediaPlayer is None:
            self._release()
            return
        try:
            self._output = QAudioOutput(self)
            self._output.setVolume(INTRO_VOLUME)
            self._player = QMediaPlayer(self)
            self._player.setAudioOutput(self._output)
            self._player.mediaStatusChanged.connect(self._on_media_status)
            self._player.playbackStateChanged.connect(self._on_playback_state)
            self._player.setSource(QUrl.fromLocalFile(path))
            self._player.play()
        except Exception:  # QtMultimedia ausente, formato não suportado…
            self._release()

    def _on_playback_state(self, state) -> None:
        # A contagem para o drop começa quando a música realmente toca.
        if state == _MediaPlayer.PlaybackState.PlayingState and self._drop_timer is None:
            self._drop_timer = QTimer(self)
            self._drop_timer.setSingleShot(True)
            self._drop_timer.timeout.connect(self._trigger_drop)
            self._drop_timer.start(INTRO_DROP_MS)

    def _on_media_status(self, status) -> None:
        if status in (
            _MediaPlayer.MediaStatus.EndOfMedia,
            _MediaPlayer.MediaStatus.InvalidMedia,
        ):
            self._trigger_drop()

    def _apply_volume(self, volume: float) -> None:
        if self._output is not None:
            self._output.setVolume(max(0.0, min(1.0, volume)))

    def _stop_audio(self) -> None:
        if self._player is not None:
            try:
                self._player.stop()
            except Exception:
                pass
        self._apply_volume(0.0)

    # --------------------------------------------------------------- animação

    def _tick(self) -> None:
        now = time.monotonic()
        if self._dropped and self._burst_start is not None:
            self._burst = min(1.0, (now - self._burst_start) * 1000 / _BURST_MS)
            # A música vai sumindo enquanto a animação do drop acontece.
            self._apply_volume(INTRO_VOLUME * (1 - self._burst))
            if self._burst >= 1.0 and not self._released:
                self._release()
        self.update()

    def _pulse(self) -> float:
        return ((time.monotonic() - self._t0) * 1000 % _PULSE_MS) / _PULSE_MS

    def _trigger_drop(self) -> None:
        if self._dropped or self._released:
            return
        self._dropped = True
        self._burst_start = time.monotonic()
        self._burst = 0.0

    def _release(self) -> None:
        if self._released:
            return
        self._released = True
        self._anim.stop()
        if self._drop_timer is not None:
            self._drop_timer.stop()
        self._stop_audio()
        self.skip_btn.hide()

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(260)
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.setEasingCurve(QEasingCurve.Type.InQuad)
        self._fade.finished.connect(self._finish)
        self._fade.start()

    def _finish(self) -> None:
        # Emite antes de fechar para a janela principal existir quando esta sair.
        self.finished.emit()
        self.close()

    def _skip(self) -> None:
        self._release()

    # -------------------------------------------------------------------- UI

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()

        frame = QRectF(0.5, 0.5, width - 1, height - 1)
        shape = QPainterPath()
        shape.addRoundedRect(frame, 22, 22)
        painter.setClipPath(shape)

        painter.fillPath(shape, _BG)

        center = QPointF(width / 2, height * 0.42)
        glow = QRadialGradient(center, max(width, height) * 0.72)
        inner = QColor(self._accent)
        inner.setAlphaF(0.55)
        middle = QColor(self._accent)
        middle.setAlphaF(0.08)
        glow.setColorAt(0.0, inner)
        glow.setColorAt(0.42, middle)
        glow.setColorAt(1.0, _BG)
        painter.fillRect(self.rect(), glow)

        self._paint_rings(painter, center)
        if self._dropped:
            self._paint_burst(painter, center)
        self._layout_logo(painter, center)
        self._paint_texts(painter, center)

        painter.setClipping(False)
        border = QColor(255, 255, 255, 20)
        painter.setPen(QPen(border, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(frame, 22, 22)
        painter.end()

    def _paint_rings(self, painter: QPainter, center: QPointF) -> None:
        pulse = self._pulse()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for index in range(3):
            phase = (pulse + index / 3) % 1
            radius = 90 + phase * (420 if self._dropped else 300)
            color = QColor(self._accent)
            color.setAlphaF((1 - phase) * (0.30 if self._dropped else 0.16))
            painter.setPen(QPen(color, 2.4 if self._dropped else 1.4))
            painter.drawEllipse(center, radius, radius)

    def _paint_burst(self, painter: QPainter, center: QPointF) -> None:
        eased = self._ease_out.valueForProgress(self._burst)

        if self._burst < 0.35:
            flash = QColor(255, 255, 255)
            flash.setAlphaF((1 - self._burst / 0.35) * 0.35)
            painter.fillRect(self.rect(), flash)

        wave = QColor(self._accent)
        wave.setAlphaF((1 - eased) * 0.85)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(wave, 6 * max(0.05, 1 - eased)))
        painter.drawEllipse(center, 110 + eased * 520, 110 + eased * 520)

        inner = QColor(self._accent)
        inner.setAlphaF((1 - eased) * 0.45)
        painter.setPen(QPen(inner, 3 * max(0.05, 1 - eased)))
        painter.drawEllipse(center, 60 + eased * 380, 60 + eased * 380)

    def _layout_logo(self, painter: QPainter, center: QPointF) -> None:
        scale = 1.0
        if self._dropped:
            scale = 1 + self._elastic.valueForProgress(self._burst) * 0.35
        radius = 54 * scale

        halo = QRadialGradient(center, radius * 2.1)
        halo_color = QColor(self._accent)
        halo_color.setAlphaF(0.65 if self._dropped else 0.35)
        halo.setColorAt(0.0, halo_color)
        halo.setColorAt(0.55, QColor(0, 0, 0, 0))
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center, radius * 2.1, radius * 2.1)

        gradient = QRadialGradient(
            QPointF(center.x() - radius * 0.35, center.y() - radius * 0.45), radius * 1.9
        )
        gradient.setColorAt(0.0, self._accent.lighter(118))
        soft = QColor(self._accent)
        soft.setAlphaF(0.55)
        gradient.setColorAt(1.0, soft)
        painter.setBrush(gradient)
        painter.drawEllipse(center, radius, radius)

        # Seta de download em branco.
        white = QColor("#FFFFFF")
        painter.setBrush(white)
        stem = QRectF(
            center.x() - 4 * scale, center.y() - 24 * scale, 8 * scale, 22 * scale
        )
        painter.drawRoundedRect(stem, 3 * scale, 3 * scale)
        arrow = QPainterPath()
        arrow.moveTo(center.x(), center.y() + 18 * scale)
        arrow.lineTo(center.x() - 14 * scale, center.y() + 2 * scale)
        arrow.lineTo(center.x() + 14 * scale, center.y() + 2 * scale)
        arrow.closeSubpath()
        painter.drawPath(arrow)
        painter.drawRoundedRect(
            QRectF(center.x() - 16 * scale, center.y() + 26 * scale, 32 * scale, 5 * scale),
            2.5 * scale,
            2.5 * scale,
        )

    def _paint_texts(self, painter: QPainter, center: QPointF) -> None:
        title_font = QFont("Segoe UI", 12)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        title_color = QColor(255, 255, 255)
        title_color.setAlphaF(0.92)
        painter.setPen(title_color)
        painter.drawText(
            QRectF(0, center.y() + 80, self.width(), 28),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop),
            "YT Downloader",
        )

        song_font = QFont("Segoe UI", 9)
        painter.setFont(song_font)
        song_color = QColor(255, 255, 255)
        song_color.setAlphaF(0.45)
        painter.setPen(song_color)
        painter.drawText(
            QRectF(0, center.y() + 108, self.width(), 24),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop),
            INTRO_SONG_TITLE,
        )
