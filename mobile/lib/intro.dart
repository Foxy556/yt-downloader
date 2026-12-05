import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:just_audio/just_audio.dart';
import 'package:path_provider/path_provider.dart';

import 'downloader.dart';
import 'models.dart';

/// Música da introdução (YouTube Music).
const introVideoId = 'JWxoRY7AFSw';
const introSongTitle = 'Flower In A Hurricane';

/// Um minuto de introdução: o drop anima no fim (60 s menos os 2,4 s da
/// animação) e o app é liberado ao completar o minuto.
const introDropAt = Duration(milliseconds: 57600);

/// Volume da música durante a introdução.
const introVolume = 0.32;

/// Quantos segundos o aviso de "Pular" demora para aparecer.
const _skipAfter = Duration(milliseconds: 1200);

/// Introdução animada: toca a música em volume baixo por um minuto, dispara a
/// animação do drop no fim e só então mostra o app.
class IntroGate extends StatefulWidget {
  const IntroGate({super.key, required this.child});

  final Widget child;

  @override
  State<IntroGate> createState() => _IntroGateState();
}

class _IntroGateState extends State<IntroGate> with TickerProviderStateMixin {
  final DownloaderService _service = DownloaderService();
  final AudioPlayer _player = AudioPlayer();

  late final AnimationController _pulse = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 2600),
  )..repeat();

  late final AnimationController _burst = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 2400),
  );

  StreamSubscription<Duration>? _positionSub;
  StreamSubscription<PlayerState>? _stateSub;
  StreamSubscription<PlaybackEvent>? _eventSub;
  Timer? _skipTimer;
  Timer? _fallbackTimer;
  Timer? _dropTimer;

  bool _showSkip = false;
  bool _dropped = false;
  bool _released = false;
  bool _closed = false;

  @override
  void initState() {
    super.initState();
    _burst.addListener(_onBurstTick);
    _skipTimer = Timer(_skipAfter, () {
      if (mounted && !_released) setState(() => _showSkip = true);
    });
    _start();
  }

  @override
  void dispose() {
    _skipTimer?.cancel();
    _fallbackTimer?.cancel();
    _dropTimer?.cancel();
    _positionSub?.cancel();
    _stateSub?.cancel();
    _eventSub?.cancel();
    _pulse.dispose();
    _burst.dispose();
    _player.dispose();
    super.dispose();
  }

  // ------------------------------------------------------------------ áudio

  Future<void> _start() async {
    // Se o áudio não resolver rápido, o app abre normalmente.
    _fallbackTimer = Timer(const Duration(seconds: 45), () {
      if (!_dropped) _release();
    });

    try {
      final file = await _introAudioFile();
      await _player.setFilePath(file.path);
      if (_closed) return;
      await _player.setVolume(introVolume);

      // O áudio começou: a introdução segue até o drop.
      _fallbackTimer?.cancel();
      _dropTimer = Timer(introDropAt, _triggerDrop);
      _listen();

      // `play()` só completa quando a música termina — não pode ser aguardado.
      unawaited(_player.play());
    } catch (error) {
      // Sem rede ou faixa indisponível: entra direto no app.
      _release();
    }
  }

  /// Baixa a música uma única vez e reutiliza o arquivo nas próximas aberturas.
  Future<File> _introAudioFile() async {
    final base = await getApplicationSupportDirectory();
    final dir = Directory('${base.path}/intro');
    await dir.create(recursive: true);
    final cached = File('${dir.path}/intro-$introVideoId.m4a');
    if (await cached.exists() && await cached.length() > 200000) return cached;

    final result = await _service
        .download(
          url: 'https://www.youtube.com/watch?v=$introVideoId',
          audioOnly: true,
          outDir: dir.path,
          onProgress: (_) {},
          token: CancelToken(),
        )
        .timeout(const Duration(seconds: 40));
    final file = File(result.path);
    if (!await file.exists() || await file.length() < 200000) {
      throw const DownloadUnsupported('Música da introdução indisponível.');
    }
    return file;
  }

  void _listen() {
    // Rede de segurança: se a posição passar do drop (timer atrasado), dispara.
    _positionSub = _player.positionStream.listen((position) {
      if (!_dropped && position >= introDropAt) _triggerDrop();
    });
    _stateSub = _player.playerStateStream.listen((state) {
      if (state.processingState == ProcessingState.completed) _triggerDrop();
    });
    _eventSub = _player.playbackEventStream.listen(
      (_) {},
      onError: (Object error) {
        debugPrint('[intro] erro no player: $error');
        _triggerDrop();
      },
    );
  }

  void _onBurstTick() {
    // A música vai sumindo enquanto a animação do drop acontece.
    if (!_closed) {
      final remaining = (1 - _burst.value).clamp(0.0, 1.0);
      _player.setVolume(introVolume * remaining);
    }
  }

  // --------------------------------------------------------------- animação

  void _triggerDrop() {
    if (_dropped || _closed) return;
    _dropTimer?.cancel();
    debugPrint('[intro] drop disparado');
    setState(() => _dropped = true);
    _burst.forward(from: 0).whenComplete(() {
      if (!_closed) _release();
    });
  }

  void _release() {
    if (_released) return;
    _dropTimer?.cancel();
    debugPrint('[intro] app liberado');
    setState(() {
      _released = true;
      _showSkip = false;
    });
    _closePlayer();
  }

  Future<void> _closePlayer() async {
    if (_closed) return;
    _closed = true;
    _skipTimer?.cancel();
    _fallbackTimer?.cancel();
    await _positionSub?.cancel();
    await _stateSub?.cancel();
    try {
      await _player.stop();
      await _player.dispose();
    } catch (_) {
      // player já descartado
    }
  }

  void _skip() {
    _closePlayer();
    setState(() {
      _released = true;
      _showSkip = false;
    });
  }

  // -------------------------------------------------------------------- UI

  @override
  Widget build(BuildContext context) {
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 420),
      switchInCurve: Curves.easeOut,
      switchOutCurve: Curves.easeIn,
      child: _released ? widget.child : _buildIntro(context),
    );
  }

  Widget _buildIntro(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return ColoredBox(
      color: const Color(0xFF0B0E13),
      child: Scaffold(
        backgroundColor: Colors.transparent,
        body: Stack(
          fit: StackFit.expand,
          children: [
            // Fundo com brilho da cor de destaque.
            DecoratedBox(
              decoration: BoxDecoration(
                color: const Color(0xFF0B0E13),
                gradient: RadialGradient(
                  center: const Alignment(0, -0.12),
                  radius: 0.62,
                  colors: [
                    scheme.primary.withValues(alpha: 0.55),
                    scheme.primary.withValues(alpha: 0.08),
                    const Color(0xFF0B0E13),
                  ],
                  stops: const [0.0, 0.55, 1.0],
                ),
              ),
            ),
            // Anéis pulsando devagar.
            AnimatedBuilder(
              animation: _pulse,
              builder: (context, _) => CustomPaint(
                painter: _RingsPainter(
                  progress: _pulse.value,
                  color: scheme.primary,
                  intense: _dropped,
                ),
              ),
            ),
            // Explosão do drop.
            if (_dropped)
              AnimatedBuilder(
                animation: _burst,
                builder: (context, _) => CustomPaint(
                  painter: _BurstPainter(
                    progress: _burst.value,
                    color: scheme.primary,
                  ),
                ),
              ),
            SafeArea(
              child: Column(
                children: [
                  const Spacer(),
                  AnimatedBuilder(
                    animation: _burst,
                    builder: (context, _) => _AnimatedLogo(
                      dropProgress: _burst.value,
                      dropped: _dropped,
                    ),
                  ),
                  const SizedBox(height: 26),
                  Text(
                    'YT Downloader',
                    style: theme.textTheme.titleMedium?.copyWith(
                      color: Colors.white.withValues(alpha: 0.92),
                      fontWeight: FontWeight.w600,
                      letterSpacing: 0.6,
                    ),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    introSongTitle,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: Colors.white.withValues(alpha: 0.45),
                    ),
                  ),
                  const Spacer(),
                  SizedBox(
                    height: 56,
                    child: AnimatedOpacity(
                      duration: const Duration(milliseconds: 350),
                      opacity: _showSkip ? 1 : 0,
                      child: TextButton(
                        onPressed: _showSkip ? _skip : null,
                        child: Text(
                          'Pular introdução',
                          style: TextStyle(
                            color: Colors.white.withValues(alpha: 0.65),
                          ),
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Logo que pulsa com a música e "estoura" no drop.
class _AnimatedLogo extends StatelessWidget {
  const _AnimatedLogo({required this.dropProgress, required this.dropped});

  final double dropProgress;
  final bool dropped;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final scale = dropped
        ? 1 + Curves.elasticOut.transform(dropProgress) * 0.35
        : 1.0;

    return Transform.scale(
      scale: scale,
      child: Container(
        width: 108,
        height: 108,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          gradient: LinearGradient(
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
            colors: [scheme.primary, scheme.primary.withValues(alpha: 0.55)],
          ),
          boxShadow: [
            BoxShadow(
              color: scheme.primary.withValues(alpha: dropped ? 0.65 : 0.35),
              blurRadius: dropped ? 42 : 24,
              spreadRadius: dropped ? 8 : 2,
            ),
          ],
        ),
        child: const Icon(
          Icons.download_for_offline_outlined,
          size: 54,
          color: Colors.white,
        ),
      ),
    );
  }
}

/// Anéis concêntricos que respiram lentamente.
class _RingsPainter extends CustomPainter {
  const _RingsPainter({
    required this.progress,
    required this.color,
    required this.intense,
  });

  final double progress;
  final Color color;
  final bool intense;

  @override
  void paint(Canvas canvas, Size size) {
    final center = Offset(size.width / 2, size.height * 0.42);
    final paint = Paint()..style = PaintingStyle.stroke;

    for (var i = 0; i < 3; i++) {
      final phase = (progress + i / 3) % 1;
      final radius = 90 + phase * (intense ? 420 : 300);
      paint
        ..color = color.withValues(alpha: (1 - phase) * (intense ? 0.30 : 0.16))
        ..strokeWidth = intense ? 2.4 : 1.4;
      canvas.drawCircle(center, radius, paint);
    }
  }

  @override
  bool shouldRepaint(_RingsPainter old) =>
      old.progress != progress || old.intense != intense || old.color != color;
}

/// Flash + onda que saem do logo no drop.
class _BurstPainter extends CustomPainter {
  const _BurstPainter({required this.progress, required this.color});

  final double progress;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final center = Offset(size.width / 2, size.height * 0.42);
    final eased = Curves.easeOutCubic.transform(progress);

    // Flash rápido no começo.
    if (progress < 0.35) {
      final flash = (1 - progress / 0.35) * 0.35;
      canvas.drawRect(
        Offset.zero & size,
        Paint()..color = Colors.white.withValues(alpha: flash),
      );
    }

    final wave = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 6 * (1 - eased).clamp(0.05, 1.0)
      ..color = color.withValues(alpha: (1 - eased) * 0.85);
    canvas.drawCircle(center, 110 + eased * 520, wave);

    final wave2 = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 3 * (1 - eased).clamp(0.05, 1.0)
      ..color = color.withValues(alpha: (1 - eased) * 0.45);
    canvas.drawCircle(center, 60 + eased * 380, wave2);
  }

  @override
  bool shouldRepaint(_BurstPainter old) =>
      old.progress != progress || old.color != color;
}
