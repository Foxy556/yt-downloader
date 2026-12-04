import 'dart:async';
import 'dart:convert';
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

/// Entrada de playlist (id do vídeo + título).
class _PlaylistEntry {
  const _PlaylistEntry(this.videoId, this.title);

  final String videoId;
  final String title;
}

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

  /// URL direta da melhor faixa de áudio (M4A) de um vídeo.
  ///
  /// Usada pela introdução animada, que toca uma música sem baixar nada.
  Future<String> audioStreamUrl(String videoId) async {
    final yt = YoutubeExplode();
    try {
      final manifest = await _fetchManifest(yt, VideoId(videoId), audioOnly: true);
      final audio = manifest.audioOnly.toList();
      if (audio.isEmpty) {
        throw const DownloadUnsupported('Nenhuma faixa de áudio disponível.');
      }
      final mp4 = audio.where((s) => s.container == StreamContainer.mp4).toList();
      final pool = mp4.isNotEmpty ? mp4 : audio;
      pool.sort((a, b) => a.size.totalBytes.compareTo(b.size.totalBytes));
      return pool.last.url.toString();
    } finally {
      yt.close();
    }
  }

  /// Título e quantidade de vídeos de uma playlist (sem listar todos).
  Future<({String title, int count})> fetchPlaylistInfo(String url) async {
    final yt = YoutubeExplode();
    try {
      final playlist = await yt.playlists.get(url);
      return (title: playlist.title, count: playlist.videoCount ?? 0);
    } finally {
      yt.close();
    }
  }

  /// Vídeos de uma playlist, na ordem do YouTube.
  ///
  /// O `youtube_explode_dart` 3.1.0 devolve lista vazia (os itens da página
  /// chegam sem `channelId` e o pacote os descarta), então a listagem é feita
  /// aqui: lê o `ytInitialData` da página e pagina pelo `browse` do YouTube.
  Future<({String title, List<QueueItem> items})> fetchPlaylistVideos(String url) async {
    final playlistId =
        RegExp(r'[?&]list=([A-Za-z0-9_-]+)').firstMatch(url)?.group(1);
    if (playlistId == null) {
      throw const DownloadUnsupported('Informe o link de uma playlist do YouTube.');
    }

    final entries = await _listPlaylistVideos(playlistId);
    if (entries.isEmpty) {
      return (title: '', items: const <QueueItem>[]);
    }

    var title = '';
    try {
      title = (await fetchPlaylistInfo(url)).title;
    } catch (_) {
      // sem o título, a tela usa a contagem
    }

    return (
      title: title,
      items: entries
          .map(
            (entry) => QueueItem(
              'https://www.youtube.com/watch?v=${entry.videoId}',
              title: entry.title.isEmpty ? null : entry.title,
            ),
          )
          .toList(),
    );
  }

  static const _browserUserAgent =
      'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36';

  Future<List<_PlaylistEntry>> _listPlaylistVideos(String playlistId) async {
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 20);
    try {
      final pageUrl = Uri.parse(
        'https://www.youtube.com/playlist?list=$playlistId&hl=pt&gl=BR',
      );
      final page = await _httpGet(client, pageUrl);
      final data = _extractJsonAfter(page, 'ytInitialData');
      if (data == null) return const [];

      final apiKey =
          RegExp(r'"INNERTUBE_API_KEY":"([^"]+)"').firstMatch(page)?.group(1);
      final clientVersion =
          RegExp(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"').firstMatch(page)?.group(1) ??
              '2.20240101.00.00';

      final entries = <_PlaylistEntry>[];
      final seen = <String>{};
      _collectPlaylistEntries(data, entries, seen);
      var token = _firstContinuation(data);

      var guard = 0;
      while (token != null && apiKey != null && guard++ < 40) {
        final body = jsonEncode({
          'context': {
            'client': {
              'clientName': 'WEB',
              'clientVersion': clientVersion,
              'hl': 'pt',
              'gl': 'BR',
            },
          },
          'continuation': token,
        });
        final chunk = await _httpPostJson(
          client,
          Uri.parse('https://www.youtube.com/youtubei/v1/browse?key=$apiKey&prettyPrint=false'),
          body,
        );
        if (chunk == null) break;
        final before = entries.length;
        _collectPlaylistEntries(chunk, entries, seen);
        token = _firstContinuation(chunk);
        if (entries.length == before && token == null) break;
      }

      return entries;
    } finally {
      client.close(force: true);
    }
  }

  Future<String> _httpGet(HttpClient client, Uri url) async {
    final request = await client.getUrl(url);
    request.headers.set(HttpHeaders.userAgentHeader, _browserUserAgent);
    request.headers.set(HttpHeaders.acceptLanguageHeader, 'pt-BR,pt;q=0.9,en;q=0.8');
    final response = await request.close();
    if (response.statusCode != 200) {
      throw DownloadUnsupported('O YouTube respondeu HTTP ${response.statusCode}.');
    }
    return response.transform(utf8.decoder).join();
  }

  Future<Map<String, dynamic>?> _httpPostJson(
    HttpClient client,
    Uri url,
    String body,
  ) async {
    try {
      final request = await client.postUrl(url);
      request.headers.set(HttpHeaders.userAgentHeader, _browserUserAgent);
      request.headers.contentType = ContentType.json;
      request.write(body);
      final response = await request.close();
      if (response.statusCode != 200) return null;
      final text = await response.transform(utf8.decoder).join();
      final json = jsonDecode(text);
      return json is Map<String, dynamic> ? json : null;
    } catch (_) {
      return null;
    }
  }

  /// Extrai o objeto JSON que começa depois de `marker` (ex.: `ytInitialData`).
  Map<String, dynamic>? _extractJsonAfter(String html, String marker) {
    final markerAt = html.indexOf(marker);
    if (markerAt < 0) return null;
    final start = html.indexOf('{', markerAt);
    if (start < 0) return null;

    var depth = 0;
    var inString = false;
    var escaped = false;
    for (var i = start; i < html.length; i++) {
      final ch = html[i];
      if (inString) {
        if (escaped) {
          escaped = false;
        } else if (ch == r'\') {
          escaped = true;
        } else if (ch == '"') {
          inString = false;
        }
        continue;
      }
      if (ch == '"') {
        inString = true;
      } else if (ch == '{') {
        depth++;
      } else if (ch == '}') {
        depth--;
        if (depth == 0) {
          try {
            final decoded = jsonDecode(html.substring(start, i + 1));
            return decoded is Map<String, dynamic> ? decoded : null;
          } catch (_) {
            return null;
          }
        }
      }
    }
    return null;
  }

  void _collectPlaylistEntries(
    Object? node,
    List<_PlaylistEntry> out,
    Set<String> seen,
  ) {
    if (node is Map) {
      final renderer = node['playlistVideoRenderer'];
      if (renderer is Map) {
        final id = renderer['videoId'];
        if (id is String && id.length == 11 && seen.add(id)) {
          out.add(_PlaylistEntry(id, _rendererTitle(renderer)));
        }
      }
      // Marcação nova do YouTube (2024+): um “card” por vídeo da playlist.
      final lockup = node['lockupViewModel'];
      if (lockup is Map) {
        final id = lockup['contentId'];
        final type = lockup['contentType'];
        final isVideo = type == null || type == 'LOCKUP_CONTENT_TYPE_VIDEO';
        if (isVideo && id is String && id.length == 11 && seen.add(id)) {
          out.add(_PlaylistEntry(id, _lockupTitle(lockup)));
        }
      }
      for (final value in node.values) {
        _collectPlaylistEntries(value, out, seen);
      }
    } else if (node is List) {
      for (final value in node) {
        _collectPlaylistEntries(value, out, seen);
      }
    }
  }

  String _rendererTitle(Map renderer) {
    final title = renderer['title'];
    if (title is Map) {
      final runs = title['runs'];
      if (runs is List && runs.isNotEmpty && runs.first is Map) {
        final text = (runs.first as Map)['text'];
        if (text is String) return text;
      }
      final simple = title['simpleText'];
      if (simple is String) return simple;
    }
    return '';
  }

  String _lockupTitle(Map lockup) {
    final metadata = lockup['metadata'];
    if (metadata is Map) {
      final view = metadata['lockupMetadataViewModel'];
      if (view is Map) {
        final title = view['title'];
        if (title is Map) {
          final content = title['content'];
          if (content is String) return content;
        }
      }
    }
    return '';
  }

  /// Token da última continuação encontrada na resposta do YouTube.
  String? _firstContinuation(Object? node) {
    String? found;
    void walk(Object? current) {
      if (current is Map) {
        final command = current['continuationCommand'];
        if (command is Map) {
          final token = command['token'];
          if (token is String && token.isNotEmpty) found = token;
        }
        for (final value in current.values) {
          walk(value);
        }
      } else if (current is List) {
        for (final value in current) {
          walk(value);
        }
      }
    }

    walk(node);
    return found;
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
