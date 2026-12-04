import 'dart:async';
import 'dart:io';

import 'package:youtube_explode_dart/youtube_explode_dart.dart';

import 'models.dart';
import 'utils.dart';

/// Clientes do YouTube que entregam faixas de áudio (M4A/Opus) sem exigir
/// PO Token nem resolução de desafio JS no dispositivo.
const _iosProducerClient = YoutubeApiClient(
  {
    'context': {
      'client': {
        'clientName': 'IOS_PRODUCER',
        'clientVersion': '0.147.945',
        'deviceMake': 'Apple',
        'deviceModel': 'iPhone16,2',
        'userAgent':
            'com.google.ios.youtubeproducer/0.147.945 (iPhone16,2; U; CPU iOS 18_3_2 like Mac OS X;)',
        'osName': 'iPhone',
        'osVersion': '18.3.2.22D82',
        'hl': 'en',
        'timeZone': 'UTC',
        'utcOffsetMinutes': 0,
      },
    },
  },
  'https://www.youtube.com/youtubei/v1/player?prettyPrint=false',
);

const _visionOsClient = YoutubeApiClient(
  {
    'context': {
      'client': {
        'clientName': 'VISIONOS',
        'clientVersion': '1.02',
        'deviceMake': 'Apple',
        'deviceModel': 'RealityDevice17,1',
        'userAgent':
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7_3) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15',
        'osName': 'visionOS',
        'osVersion': '26.5.23O471',
        'hl': 'en',
        'timeZone': 'UTC',
        'utcOffsetMinutes': 0,
      },
    },
  },
  'https://www.youtube.com/youtubei/v1/player?prettyPrint=false',
);

/// Resultado de um download concluído.
class DownloadResult {
  const DownloadResult({
    required this.path,
    required this.bytes,
    required this.title,
    required this.container,
  });

  final String path;
  final int bytes;
  final String title;
  final String container;
}

/// Erro de formato/stream não suportado (mensagem amigável para a UI).
class DownloadUnsupported implements Exception {
  const DownloadUnsupported(this.message);

  final String message;

  @override
  String toString() => message;
}

/// Resolve metadados e baixa mídia do YouTube diretamente no dispositivo.
///
/// Não usa backend nem Python: a extração é feita em Dart pelo
/// `youtube_explode_dart` e o arquivo é gravado com streams nativas do Dart.
class DownloaderService {
  /// Busca título, autor, duração e miniatura de um vídeo.
  Future<MediaInfo> fetchInfo(String url) async {
    final yt = YoutubeExplode();
    try {
      final video = await yt.videos.get(url);
      return MediaInfo(
        videoId: video.id.value,
        title: video.title,
        author: video.author,
        duration: video.duration ?? Duration.zero,
        thumbnailUrl: video.thumbnails.highResUrl,
      );
    } finally {
      yt.close();
    }
  }

  /// Busca título e vídeos de uma playlist do YouTube.
  Future<({String title, List<QueueItem> items})> fetchPlaylistVideos(String url) async {
    final yt = YoutubeExplode();
    try {
      final playlist = await yt.playlists.get(url);
      final videos = await yt.playlists.getVideos(playlist.id).toList();
      final items = videos
          .map((v) => QueueItem(v.url, title: v.title))
          .toList();
      return (title: playlist.title, items: items);
    } finally {
      yt.close();
    }
  }

  /// Baixa a melhor faixa possível para o formato pedido.
  ///
  /// [audioOnly] busca a melhor faixa só de áudio (M4A/WEBM) e
  /// [maxHeight] limita a altura do vídeo (MP4 com áudio embutido).
  Future<DownloadResult> download({
    required String url,
    required bool audioOnly,
    int? maxHeight,
    required String outDir,
    required void Function(DownloadProgress) onProgress,
    CancelToken? token,
  }) async {
    final yt = YoutubeExplode();
    void closeClient() => yt.close();
    token?.addListener(closeClient);
    File? file;
    try {
      if (token?.isCancelled ?? false) {
        throw const DownloadCancelled();
      }
      final video = await yt.videos.get(url);
      if (token?.isCancelled ?? false) {
        throw const DownloadCancelled();
      }
      final manifest = await _fetchManifest(
        yt,
        video.id,
        audioOnly: audioOnly,
        token: token,
      );
      if (token?.isCancelled ?? false) {
        throw const DownloadCancelled();
      }
      final stream = _pickStream(manifest, audioOnly: audioOnly, maxHeight: maxHeight);

      if (stream == null) {
        throw DownloadUnsupported(
          audioOnly
              ? 'Nenhuma faixa de áudio disponível para este vídeo.'
              : 'Nenhuma faixa MP4 com vídeo e áudio disponível. Tente o modo Áudio.',
        );
      }

      final extension = _extensionFor(stream, audioOnly: audioOnly);
      final baseName = '${sanitizeFileName(video.title)} [${video.id.value}]';
      await ensureDirectory(outDir);
      file = File('$outDir/$baseName.$extension');

      final total = stream.size.totalBytes;
      final sink = file.openWrite();
      var received = 0;
      final stopwatch = Stopwatch()..start();
      var lastEmit = 0;

      try {
        final response = yt.videos.streamsClient
            .get(stream)
            .timeout(const Duration(seconds: 30));
        await for (final chunk in response) {
          if (token?.isCancelled ?? false) {
            throw const DownloadCancelled();
          }
          sink.add(chunk);
          received += chunk.length;

          final elapsed = stopwatch.elapsedMilliseconds;
          if (elapsed - lastEmit > 150) {
            lastEmit = elapsed;
            final seconds = elapsed / 1000.0;
            onProgress(
              DownloadProgress(
                received: received,
                total: total,
                speedBps: seconds > 0 ? received / seconds : 0,
              ),
            );
          }
        }
        onProgress(DownloadProgress(received: received, total: total, speedBps: 0));
      } finally {
        await sink.flush();
        await sink.close();
      }

      return DownloadResult(
        path: file.path,
        bytes: received,
        title: video.title,
        container: extension,
      );
    } catch (error) {
      // Qualquer falha (cancelamento, rede, disco): não deixa arquivo parcial
      try {
        if (file != null && await file.exists()) await file.delete();
      } catch (_) {
        // ignora falha de limpeza
      }
      if ((token?.isCancelled ?? false) && error is! DownloadCancelled) {
        throw const DownloadCancelled();
      }
      rethrow;
    } finally {
      token?.removeListener(closeClient);
      yt.close();
    }
  }

  /// Para áudio, consulta clientes que entregam M4A/Opus sem erro 403.
  /// Para vídeo, usa o fluxo padrão (muxed MP4 até 720p).
  Future<StreamManifest> _fetchManifest(
    YoutubeExplode yt,
    VideoId videoId, {
    required bool audioOnly,
    CancelToken? token,
  }) async {
    if (!audioOnly) {
      return yt.videos.streamsClient.getManifest(videoId);
    }

    Object? lastError;
    for (final client in const [_iosProducerClient, _visionOsClient]) {
      if (token?.isCancelled ?? false) {
        throw const DownloadCancelled();
      }
      try {
        final manifest = await yt.videos.streamsClient.getManifest(
          videoId,
          ytClients: [client],
        );
        if (manifest.audioOnly.isNotEmpty) {
          return manifest;
        }
      } catch (error) {
        if (token?.isCancelled ?? false) {
          throw const DownloadCancelled();
        }
        lastError = error;
      }
    }

    // Último recurso: clientes padrão caso os anteriores não retornem faixas.
    try {
      return await yt.videos.streamsClient.getManifest(videoId);
    } catch (error) {
      if (lastError != null && error is! DownloadCancelled) {
        throw lastError;
      }
      rethrow;
    }
  }

  StreamInfo? _pickStream(
    StreamManifest manifest, {
    required bool audioOnly,
    int? maxHeight,
  }) {
    if (audioOnly) {
      final audio = manifest.audioOnly.toList();
      if (audio.isEmpty) return null;
      final mp4 = audio.where((s) => s.container == StreamContainer.mp4).toList();
      final pool = mp4.isNotEmpty ? mp4 : audio;
      pool.sort((a, b) => a.size.totalBytes.compareTo(b.size.totalBytes));
      return pool.last;
    }

    final muxed = manifest.muxed.toList();
    if (muxed.isEmpty) return null;

    final filtered = maxHeight == null
        ? muxed
        : muxed.where((s) => _heightOf(s.videoQuality) <= maxHeight).toList();

    final pool = filtered.isNotEmpty ? filtered : muxed;
    pool.sort((a, b) => _heightOf(a.videoQuality).compareTo(_heightOf(b.videoQuality)));
    return pool.last;
  }

  /// Altura em pixels de uma [VideoQuality] (ex.: `high720` -> 720).
  int _heightOf(VideoQuality quality) {
    final match = RegExp(r'\d+').firstMatch(quality.qualityString);
    return match == null ? 0 : int.parse(match.group(0)!);
  }

  String _extensionFor(StreamInfo stream, {required bool audioOnly}) {
    final isMp4 = stream.container == StreamContainer.mp4;
    if (audioOnly) return isMp4 ? 'm4a' : 'webm';
    return isMp4 ? 'mp4' : 'webm';
  }
}
