"""Introdução animada do desktop — inspirada na abertura dusk do Veyra.

O mesmo espírito da intro do Veyra (DuskIntro.qml): o céu noturno esquenta até o
crepúsculo, um sol listrado nasce no horizonte, brasas sobem, a marca aparece em
camadas que pousam com squash e a câmera chuta no tempo da música. Sobre tudo
isso ficam a granulação de filme e a vinheta.

Aquecido para o nosso app: a intro dura um minuto, a música "Flower In A
Hurricane" entra no minuto 0:30 dela (não do começo) e o fim da intro (57,6 s) é
o momento em que o sol irrompe, o horizonte acende e o app é liberado. A partir
dali a música não para: só desce para o volume de fundo e segue tocando enquanto
o app é usado, até o fim da faixa. Se a música não puder ser baixada/tocada, o
app abre normalmente.
"""

from __future__ import annotations

import math
import random
import threading
import time
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QPoint,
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
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QLinearGradient,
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

# Animação do drop (o sol irrompe, o horizonte acende e o app abre).
INTRO_BURST_MS = 2_400

# O drop começa no fim do minuto, para a animação terminar junto com a intro.
INTRO_DROP_MS = INTRO_TOTAL_MS - INTRO_BURST_MS

# A música entra já no minuto 0:30 e segue depois que o app abre.
INTRO_AUDIO_START_MS = 30_000

# Volume da música durante a introdução e depois, de fundo, usando o app.
INTRO_VOLUME = 0.32
BACKGROUND_VOLUME = 0.10

_SKIP_AFTER_MS = 1200
_FALLBACK_MS = 45_000
_BURST_MS = INTRO_BURST_MS
_TICK_MS = 16
_GRAIN_STEP_MS = 42  # granulação nova a cada 42 ms (24 por segundo)

# Pousos da marca, em ms desde o começo (o halo, o selo redondo e o título).
_LAND_GLOW = 700
_LAND_BADGE = 900
_LAND_TITLE = 1120

# Paleta dusk do Veyra: noite -> crepúsculo, céu e mar.
_NIGHT = ("#07060D", "#0B0916", "#120E22", "#1B1430", "#2A1A3A")
_DUSK = ("#120F24", "#2A1C46", "#5B2C5E", "#9A4670", "#C9677E")
_SEA_NIGHT = ("#0F0B1A", "#060509")
_SEA_DUSK = ("#3A2148", "#0D0B19")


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
# Curtinhas de animação (as mesmas curvas da intro do Veyra)
# ---------------------------------------------------------------------------


def _clamp01(value: float) -> float:
    return 0.0 if value < 0 else 1.0 if value > 1 else value


def _span(t: float, start: float, end: float) -> float:
    return _clamp01((t - start) / (end - start)) if end > start else float(t >= end)


def _mix(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _mix_color(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(
        int(_mix(a.red(), b.red(), t)),
        int(_mix(a.green(), b.green(), t)),
        int(_mix(a.blue(), b.blue(), t)),
    )


def _out_cubic(t: float) -> float:
    return 1 - (1 - t) ** 3


def _out_expo(t: float) -> float:
    return 1.0 if t >= 1 else 1 - 2 ** (-10 * t)


def _in_out_sine(t: float) -> float:
    return (1 - math.cos(math.pi * t)) / 2


def _in_out_quart(t: float) -> float:
    return 8 * t ** 4 if t < 0.5 else 1 - (-2 * t + 2) ** 4 / 2


def _rnd(i: int, k: int) -> float:
    """Número pseudoaleatório fixo por brasa: a mesma intro sempre."""
    x = math.sin(i * 127.1 + k * 311.7) * 43758.5453
    return x - math.floor(x)


def _landing(t: float, appear: float, land: float, rush: float, k0: float, thud: float) -> float:
    """Pouso no tempo: deriva vindo de perto, arrancada que acelera e para seco."""
    if t >= land:
        u = t - land
        return -thud * math.exp(-u / 110) * math.sin(2 * math.pi * u / 240)
    k1 = k0 * 0.8
    start = land - rush
    if t < start:
        return _mix(k0, k1, _span(t, appear, start))
    v = _span(t, start, land)
    return k1 * (1 - v ** 3)


def _kick(t: float, beat: float, amount: float) -> float:
    """O chute da câmera no tempo: pula e volta balançando."""
    if t < beat:
        return 0.0
    u = t - beat
    return amount * math.exp(-u / 150) * math.cos(2 * math.pi * u / 320)


def _shake(t: float, beat: float, px: float, period: float, phase: float) -> float:
    if t < beat:
        return 0.0
    u = t - beat
    return px * math.exp(-u / 90) * math.sin(2 * math.pi * u / period + phase)


def _make_grain(size: int = 256, seed: int = 7) -> QPixmap:
    """Granulação de filme gerada uma vez e repetida em mosaico."""
    rnd = random.Random(seed)
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    for y in range(size):
        for x in range(size):
            value = rnd.randrange(256)
            image.setPixelColor(x, y, QColor(value, value, value, 255))
    return QPixmap.fromImage(image)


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
        self._duck: QPropertyAnimation | None = None
        self._drop_timer: QTimer | None = None

        self._t0 = time.monotonic()
        self._dropped = False
        self._released = False
        self._burst_start: float | None = None
        self._burst = 0.0

        self._night = [QColor(c) for c in _NIGHT]
        self._dusk = [QColor(c) for c in _DUSK]
        self._sea_night = [QColor(c) for c in _SEA_NIGHT]
        self._sea_dusk = [QColor(c) for c in _SEA_DUSK]
        self._grain = _make_grain()

        self.skip_btn = QPushButton("Pular introdução  ·  clique ou tecla", self)
        self.skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip_btn.setStyleSheet(
            "QPushButton { background: transparent; border: none;"
            " color: rgba(255, 255, 255, 150); font-family: 'Segoe UI';"
            " font-size: 12px; }"
            "QPushButton:hover { color: rgba(255, 255, 255, 235); }"
        )
        self.skip_btn.setGeometry(18, 700 - 52, 320, 34)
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
            # A intro começa no minuto 0:30 da música, não no começo dela.
            self._player.setPosition(INTRO_AUDIO_START_MS)
        except Exception:  # QtMultimedia ausente, formato não suportado…
            self._release()

    def _on_playback_state(self, state) -> None:
        # A contagem para o drop começa quando a música realmente toca.
        if state == _MediaPlayer.PlaybackState.PlayingState and self._drop_timer is None:
            if self._player is not None and self._player.position() < INTRO_AUDIO_START_MS:
                self._player.setPosition(INTRO_AUDIO_START_MS)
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

    def _duck_music(self) -> None:
        """Baixa a música para o volume de fundo sem cortá-la."""
        if self._player is None:
            return
        if self._output is None:
            return
        try:
            self._duck = QPropertyAnimation(self._output, b"volume", self)
            self._duck.setDuration(700)
            self._duck.setStartValue(float(self._output.volume()))
            self._duck.setEndValue(BACKGROUND_VOLUME)
            self._duck.setEasingCurve(QEasingCurve.Type.InOutSine)
            self._duck.start()
        except Exception:
            self._apply_volume(BACKGROUND_VOLUME)

    def _hand_music_to_app(self) -> None:
        """A música continua tocando depois que esta janela fecha."""
        app = QApplication.instance()
        if app is None:
            return
        for obj in (self._player, self._output):
            if obj is not None:
                try:
                    obj.setParent(app)
                except Exception:
                    pass

    # --------------------------------------------------------------- animação

    def _ms(self) -> float:
        """Relógio da cena, em ms desde o primeiro quadro."""
        if self._dropped and self._burst_start is not None:
            # No drop o relógio pula para o fim: a cena já nasce no clímax.
            return float(INTRO_DROP_MS) + (time.monotonic() - self._burst_start) * 1000
        elapsed = (time.monotonic() - self._t0) * 1000
        return min(elapsed, float(INTRO_DROP_MS))

    def _tick(self) -> None:
        if self._dropped and self._burst_start is not None:
            elapsed = (time.monotonic() - self._burst_start) * 1000
            self._burst = min(1.0, elapsed / _BURST_MS)
            # A música desce até o volume de fundo enquanto o sol irrompe.
            self._apply_volume(_mix(INTRO_VOLUME, BACKGROUND_VOLUME, self._burst))
            if self._burst >= 1.0 and not self._released:
                self._release()
        self.update()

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
        # Nada de cortar: a música só abaixa e segue no app.
        self._duck_music()
        self._hand_music_to_app()
        self.skip_btn.hide()

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(320)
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

    def keyPressEvent(self, event) -> None:
        self._skip()

    def mousePressEvent(self, event) -> None:
        self._skip()

    # -------------------------------------------------------------------- UI

    def _horizon_y(self) -> float:
        return self.height() * 0.62

    def _warm(self, ms: float) -> float:
        """Noite -> crepúsculo ao longo da intro (mais rápido depois do drop)."""
        if self._dropped:
            return 1.0
        return _in_out_sine(_span(ms, 8_000, INTRO_DROP_MS))

    def _camera(self, ms: float) -> float:
        return (
            1
            + _kick(ms, _LAND_GLOW, 0.010)
            + _kick(ms, _LAND_BADGE, 0.012)
            + _kick(ms, _LAND_TITLE, 0.034)
            + _kick(ms, INTRO_DROP_MS, 0.045)
            + 0.035 * _span(ms, 0, INTRO_DROP_MS)  # push-in lento durante o minuto
        )

    def paintEvent(self, event) -> None:
        ms = self._ms()
        warm = self._warm(ms)
        burst = self._burst if self._dropped else 0.0
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()

        frame = QRectF(0.5, 0.5, width - 1, height - 1)
        shape = QPainterPath()
        shape.addRoundedRect(frame, 22, 22)
        painter.setClipPath(shape)

        horizon = self._horizon_y()
        self._paint_sky(painter, warm, horizon, height)
        self._paint_sun(painter, ms, warm, burst, horizon)
        self._paint_horizon(painter, ms, horizon, width, burst)
        self._paint_embers(painter, ms, horizon, height, burst)

        # Câmera: tudo o que é cena se move com o chute e o tremor.
        painter.save()
        camera = self._camera(ms)
        shake_x = _shake(ms, _LAND_GLOW, 1.4, 46, 0) + _shake(ms, _LAND_TITLE, 3.4, 46, 0)
        shake_y = _shake(ms, _LAND_GLOW, 1.0, 38, 1) + _shake(ms, _LAND_TITLE, 2.4, 38, 1)
        painter.translate(width / 2 + shake_x, horizon + shake_y)
        painter.scale(camera, camera)
        painter.translate(-width / 2, -horizon)
        self._paint_wordmark(painter, ms, width, horizon)
        painter.restore()

        self._paint_film(painter, ms, width, height)

        painter.setClipping(False)
        painter.setPen(QPen(QColor(255, 255, 255, 22), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(frame, 22, 22)
        painter.end()

    # -------------------------------------------------------------- paisagem

    def _paint_sky(self, painter: QPainter, warm: float, horizon: float, height: float) -> None:
        sky = QLinearGradient(0, 0, 0, horizon)
        for index, (night, dusk) in enumerate(zip(self._night, self._dusk)):
            stop = index / (len(self._night) - 1) * 0.96
            sky.setColorAt(stop, _mix_color(night, dusk, warm))
        painter.fillRect(QRectF(0, 0, self.width(), horizon + 1), sky)

        sea = QLinearGradient(0, horizon, 0, height)
        sea.setColorAt(0, _mix_color(self._sea_night[0], self._sea_dusk[0], warm))
        sea.setColorAt(1, _mix_color(self._sea_night[1], self._sea_dusk[1], warm))
        painter.fillRect(QRectF(0, horizon, self.width(), height - horizon), sea)

    def _sun_progress(self, ms: float, burst: float) -> float:
        """Sobe devagar durante a intro e se põe no mar durante o drop."""
        rise = _out_cubic(_span(ms, 6_000, INTRO_DROP_MS))
        setting = _in_out_quart(_span(self._burst, 0.35, 1.0)) if self._dropped else 0.0
        return max(0.0, rise - setting)

    @staticmethod
    def _gap_centre(index: int, ms: float) -> float:
        """Centro do vão `index` no disco (0 topo, 1 base), descendo devagar."""
        return 0.30 + (index + (ms / 1800) % 1) * 0.075

    def _gap_size(self, index: int, ms: float) -> float:
        """Vãos finos em cima, largos embaixo — o sol listrado do Veyra."""
        centre = self._gap_centre(index, ms)
        return 0.006 + 0.050 * _clamp01((centre - 0.30) / 0.60) ** 1.3

    def _paint_sun(self, painter: QPainter, ms: float, warm: float, burst: float, horizon: float) -> None:
        height, width = self.height(), self.width()
        sun_up = self._sun_progress(ms, burst)
        if sun_up <= 0.001:
            return
        sun_d = min(width, height) * 0.50
        centre_y = _mix(horizon + sun_d * 0.55, horizon - sun_d * 0.28, sun_up)

        painter.save()
        painter.setClipRect(QRectF(0, 0, width, horizon))
        painter.setPen(Qt.PenStyle.NoPen)

        # Clarão quente em volta do disco.
        glow = QRadialGradient(QPointF(width / 2, centre_y), sun_d * 1.15)
        hot = QColor(_mix_color(QColor("#F2A07A"), QColor("#F6B98A"), warm))
        hot.setAlphaF(0.22 + 0.30 * sun_up)
        glow.setColorAt(0.0, hot)
        mid = QColor(hot)
        mid.setAlphaF(0.08 + 0.10 * sun_up)
        glow.setColorAt(0.5, mid)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(width / 2, centre_y), sun_d * 1.15, sun_d * 1.15)

        # O disco: oito faixas separadas por vãos que mostram o céu.
        disc = QRadialGradient(QPointF(width / 2, centre_y + sun_d * 0.30), sun_d * 0.95)
        disc.setColorAt(0.0, QColor(255, 236, 205, 242))
        disc.setColorAt(0.55, _mix_color(QColor("#F7AC8C"), QColor("#F0A0BC"), warm))
        disc.setColorAt(1.0, QColor(186, 100, 140, 215))

        top = centre_y - sun_d / 2
        disc_rect = QRectF(width / 2 - sun_d / 2, top, sun_d, sun_d)
        for band in range(8):
            v0 = 0.0 if band == 0 else min(
                1.0, self._gap_centre(band - 1, ms) + self._gap_size(band - 1, ms) / 2
            )
            v1 = 1.0 if band == 7 else min(
                1.0, self._gap_centre(band, ms) - self._gap_size(band, ms) / 2
            )
            if v1 <= v0:
                continue
            band_rect = QRectF(
                width / 2 - sun_d / 2, top + v0 * sun_d, sun_d, (v1 - v0) * sun_d
            )
            painter.save()
            painter.setClipRect(band_rect, Qt.ClipOperation.IntersectClip)
            painter.setBrush(disc)
            painter.drawEllipse(disc_rect)
            painter.restore()

        # Névoa quente colada no horizonte, para o sol não acabar num corte seco.
        haze = QLinearGradient(0, horizon - 90, 0, horizon)
        soft = QColor(246, 185, 138)
        soft.setAlphaF(0.16 * sun_up)
        clear = QColor(246, 185, 138, 0)
        haze.setColorAt(0.0, clear)
        haze.setColorAt(1.0, soft)
        painter.setBrush(haze)
        painter.drawRect(QRectF(0, horizon - 90, width, 90))
        painter.restore()

        # Reflexo na água.
        if sun_up > 0.01:
            painter.save()
            painter.setClipRect(QRectF(0, horizon, width, height - horizon))
            painter.setPen(Qt.PenStyle.NoPen)
            for index in range(7):
                tone = QColor("#EF8FB0" if index % 2 else "#F6B98A")
                band_w = sun_d * (0.85 - index * 0.07) * sun_up
                lane = QLinearGradient(width / 2 - band_w / 2, 0, width / 2 + band_w / 2, 0)
                clear = QColor(tone)
                clear.setAlphaF(0.0)
                tone.setAlphaF((0.42 - index * 0.045) * sun_up)
                lane.setColorAt(0.0, clear)
                lane.setColorAt(0.5, tone)
                lane.setColorAt(1.0, clear)
                y = horizon + 6 + (height - horizon) * 0.62 * ((index + 1) / 7) ** 1.7
                painter.setBrush(lane)
                painter.drawRoundedRect(
                    QRectF(width / 2 - band_w / 2, y, band_w, 1.4 + index * 0.7), 1, 1
                )
            painter.restore()

    def _paint_horizon(self, painter: QPainter, ms: float, horizon: float, width: float, burst: float) -> None:
        # Acende no drop: a linha alarga e ganha um clarão.
        on = _out_expo(_span(self._burst, 0.0, 0.16)) if self._dropped else _out_expo(_span(ms, 4_000, 20_000)) * 0.35
        if on <= 0.01:
            return
        line_w = width * _mix(0.22, 0.96, on)
        glow = QLinearGradient(width / 2 - line_w / 2, 0, width / 2 + line_w / 2, 0)
        edge = QColor("#F8C79A")
        edge.setAlphaF(0.0)
        core = QColor("#FFF1D6")
        core.setAlphaF(0.85 * on)
        glow.setColorAt(0.0, edge)
        glow.setColorAt(0.5, core)
        glow.setColorAt(1.0, edge)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawRect(QRectF(width / 2 - line_w / 2, horizon - 1.6, line_w, 3.2))
        halo = QRadialGradient(QPointF(width / 2, horizon), line_w * 0.5)
        soft = QColor("#F29AC0")
        soft.setAlphaF(0.28 * on)
        halo.setColorAt(0.0, soft)
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(width / 2, horizon), line_w * 0.5, line_w * 0.22)

    def _paint_embers(self, painter: QPainter, ms: float, horizon: float, height: float, burst: float) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        for index in range(18):
            born = 4_000 + _rnd(index, 1) * 46_000
            life = 1_400 + _rnd(index, 2) * 1_600
            age = ms - born
            if age <= 0 or age >= life:
                continue
            tone = _rnd(index, 9)
            color = QColor("#F8C79A" if tone < 0.4 else "#F29AC0" if tone < 0.75 else "#CDB6F8")
            alpha = math.sin(math.pi * _clamp01(age / life)) * (0.35 + 0.45 * _rnd(index, 11))
            color.setAlphaF(_clamp01(alpha + burst * 0.3))
            size = 1.6 + _rnd(index, 8) * 2.2
            x = (
                self.width() / 2
                + (_rnd(index, 3) - 0.5) * self.width() * 0.9
                + (3 + _rnd(index, 5) * 10)
                * math.sin(age * (0.002 + _rnd(index, 6) * 0.002) + _rnd(index, 7) * 6.28)
            )
            y = horizon - 8 - _rnd(index, 10) * height * 0.18 - (30 + _rnd(index, 4) * 60) * age / 1000
            painter.setBrush(color)
            painter.drawEllipse(QPointF(x, y), size, size)

    # ---------------------------------------------------------------- a marca

    def _paint_wordmark(self, painter: QPainter, ms: float, width: float, horizon: float) -> None:
        badge_centre = QPointF(width / 2, horizon - 132)

        # Camada 1: o halo, que nasce mais longe e pousa primeiro.
        glow_k = 1 + _landing(ms, 150, _LAND_GLOW, 160, 0.42, 0.024)
        glow_alpha = _out_cubic(_span(ms, 150, 520)) * (0.38 + 0.22 * self._burst)
        halo = QRadialGradient(badge_centre, 210 * glow_k)
        tint = QColor(self._accent)
        tint.setAlphaF(glow_alpha)
        halo.setColorAt(0.0, tint)
        halo.setColorAt(0.5, QColor(self._accent.red(), self._accent.green(), self._accent.blue(), int(255 * glow_alpha * 0.25)))
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(badge_centre, 210 * glow_k, 210 * glow_k)

        # Camada 2: o selo redondo, que chega de perto e para seco.
        badge_k = 1 + _landing(ms, 330, _LAND_BADGE, 150, 0.50, 0.026)
        badge_alpha = _out_cubic(_span(ms, 330, 780))
        painter.setOpacity(badge_alpha)
        self._paint_badge(painter, badge_centre, 54 * badge_k)
        painter.setOpacity(1.0)

        # Camada 3: o título, o pouso mais forte.
        title_k = 1 + _landing(ms, 560, _LAND_TITLE, 190, 0.66, 0.030)
        title_alpha = _out_cubic(_span(ms, 560, 1_000))
        painter.setOpacity(title_alpha)
        title_font = QFont("Segoe UI", 15)
        title_font.setWeight(QFont.Weight.DemiBold)
        title_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.2)
        painter.setFont(title_font)
        painter.setPen(QColor(255, 255, 255, 238))
        painter.save()
        painter.translate(width / 2, horizon - 40)
        painter.scale(title_k, title_k)
        painter.translate(-width / 2, -(horizon - 40))
        painter.drawText(
            QRectF(0, horizon - 58, width, 36),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
            "YT DOWNLOADER",
        )
        painter.restore()
        painter.setOpacity(1.0)

        # Assinatura da música, discreta, depois do pouso.
        song_alpha = _out_cubic(_span(ms, 1_200, 1_900)) * 0.46
        if song_alpha > 0.01:
            song_font = QFont("Segoe UI", 9)
            song_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.4)
            painter.setFont(song_font)
            painter.setPen(QColor(255, 255, 255, int(255 * song_alpha)))
            painter.drawText(
                QRectF(0, horizon - 12, width, 24),
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop),
                INTRO_SONG_TITLE.upper(),
            )

    def _paint_badge(self, painter: QPainter, centre: QPointF, radius: float) -> None:
        gradient = QRadialGradient(
            QPointF(centre.x() - radius * 0.35, centre.y() - radius * 0.45), radius * 1.9
        )
        gradient.setColorAt(0.0, self._accent.lighter(118))
        soft = QColor(self._accent)
        soft.setAlphaF(0.62)
        gradient.setColorAt(1.0, soft)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(centre, radius, radius)

        # Seta de download em branco.
        painter.setBrush(QColor("#FFFFFF"))
        scale = radius / 54
        painter.drawRoundedRect(
            QRectF(centre.x() - 4 * scale, centre.y() - 24 * scale, 8 * scale, 22 * scale),
            3 * scale,
            3 * scale,
        )
        arrow = QPainterPath()
        arrow.moveTo(centre.x(), centre.y() + 18 * scale)
        arrow.lineTo(centre.x() - 14 * scale, centre.y() + 2 * scale)
        arrow.lineTo(centre.x() + 14 * scale, centre.y() + 2 * scale)
        arrow.closeSubpath()
        painter.drawPath(arrow)
        painter.drawRoundedRect(
            QRectF(centre.x() - 16 * scale, centre.y() + 26 * scale, 32 * scale, 5 * scale),
            2.5 * scale,
            2.5 * scale,
        )

    # --------------------------------------------------------------- película

    def _paint_film(self, painter: QPainter, ms: float, width: float, height: float) -> None:
        # Vinheta.
        vignette = QRadialGradient(
            QPointF(width / 2, height * 0.45), max(width, height) * 0.78
        )
        vignette.setColorAt(0.55, QColor(0, 0, 0, 0))
        vignette.setColorAt(1.0, QColor(0, 0, 0, 150))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(vignette)
        painter.drawRect(QRectF(0, 0, width, height))

        # Granulação: deslocamento novo a cada 42 ms.
        frame = int(ms // _GRAIN_STEP_MS)
        painter.setOpacity(0.085)
        painter.drawTiledPixmap(
            self.rect(),
            self._grain,
            QPoint(-(frame * 97) % 256, -(frame * 181) % 256),
        )
        painter.setOpacity(1.0)
