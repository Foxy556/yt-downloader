import 'package:flutter/foundation.dart';

/// Informações do vídeo resolvidas antes do download.
@immutable
class MediaInfo {
  const MediaInfo({
    required this.videoId,
    required this.title,
    required this.author,
    required this.duration,
    required this.thumbnailUrl,
  });

  final String videoId;
  final String title;
  final String author;
  final Duration duration;
  final String thumbnailUrl;
}

/// Alvo de download já resolvido (uma stream concreta).
@immutable
class StreamTarget {
  const StreamTarget({
    required this.url,
    required this.container,
    required this.totalBytes,
    required this.label,
  });

  final String url;
  final String container;
  final int totalBytes;
  final String label;
}

/// Progresso do download.
@immutable
class DownloadProgress {
  const DownloadProgress({
    required this.received,
    required this.total,
    required this.speedBps,
  });

  final int received;
  final int total;
  final double speedBps;

  double get fraction {
    if (total <= 0) return 0;
    return (received / total).clamp(0.0, 1.0);
  }
}

/// Estado de um item da fila.
enum QueueStatus { waiting, running, done, failed, cancelled }

/// Item da fila de downloads.
class QueueItem {
  QueueItem(this.url, {this.title});

  final String url;
  String? title;
  QueueStatus status = QueueStatus.waiting;
  String? error;
}

/// Token simples para cancelar um download em andamento.
class CancelToken {
  bool _cancelled = false;
  final List<VoidCallback> _listeners = [];

  bool get isCancelled => _cancelled;

  void addListener(VoidCallback listener) {
    if (_cancelled) {
      listener();
    } else {
      _listeners.add(listener);
    }
  }

  void removeListener(VoidCallback listener) {
    _listeners.remove(listener);
  }

  void cancel() {
    if (_cancelled) return;
    _cancelled = true;
    for (final listener in List<VoidCallback>.from(_listeners)) {
      listener();
    }
    _listeners.clear();
  }
}

/// Lançada quando o usuário cancela o download.
class DownloadCancelled implements Exception {
  const DownloadCancelled();

  @override
  String toString() => 'Download cancelado';
}
