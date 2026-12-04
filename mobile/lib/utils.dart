import 'dart:async';
import 'dart:io';

/// Formata bytes em B/KB/MB/GB.
String formatBytes(int? bytes) {
  final value = bytes ?? 0;
  if (value <= 0) return '—';
  const units = ['B', 'KB', 'MB', 'GB'];
  var size = value.toDouble();
  var unit = 0;
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024;
    unit++;
  }
  final digits = size >= 100 || unit == 0 ? 0 : 1;
  return '${size.toStringAsFixed(digits)} ${units[unit]}';
}

/// Formata velocidade em MB/s.
String formatSpeed(double bytesPerSecond) {
  if (bytesPerSecond <= 0) return '—';
  final mb = bytesPerSecond / 1024 / 1024;
  if (mb < 1) return '${(bytesPerSecond / 1024).toStringAsFixed(0)} KB/s';
  return '${mb.toStringAsFixed(1)} MB/s';
}

/// Formata duração como m:ss ou h:mm:ss.
String formatDuration(Duration? duration) {
  if (duration == null || duration.inSeconds <= 0) return '—';
  final hours = duration.inHours;
  final minutes = duration.inMinutes.remainder(60);
  final seconds = duration.inSeconds.remainder(60);
  final ss = seconds.toString().padLeft(2, '0');
  if (hours > 0) return '$hours:${minutes.toString().padLeft(2, '0')}:$ss';
  return '$minutes:$ss';
}

/// Formata data curta para a lista de histórico.
String formatDate(DateTime date) {
  final d = date.day.toString().padLeft(2, '0');
  final m = date.month.toString().padLeft(2, '0');
  final h = date.hour.toString().padLeft(2, '0');
  final min = date.minute.toString().padLeft(2, '0');
  return '$d/$m/${date.year} $h:$min';
}

/// Remove caracteres inválidos para nomes de arquivo no Android.
String sanitizeFileName(String name) {
  var clean = name.replaceAll(RegExp(r'[\\/:*?"<>|\u0000-\u001F]'), ' ').trim();
  clean = clean.replaceAll(RegExp(r'\s+'), ' ');
  if (clean.length > 90) clean = clean.substring(0, 90).trim();
  if (clean.isEmpty) clean = 'video';
  return clean;
}

/// Verifica se o texto parece uma URL http(s).
bool isProbablyUrl(String value) {
  final text = value.trim().toLowerCase();
  return text.startsWith('http://') || text.startsWith('https://');
}

/// Verifica se a URL aponta para uma playlist do YouTube.
bool isPlaylistUrl(String value) {
  final text = value.trim().toLowerCase();
  return isProbablyUrl(text) && (text.contains('list=') || text.contains('/playlist'));
}

/// Garante que o diretório existe.
Future<Directory> ensureDirectory(String path) async {
  final dir = Directory(path);
  if (!await dir.exists()) {
    await dir.create(recursive: true);
  }
  return dir;
}

/// Resume mensagens de erro (remove URLs longas e cabeçalhos HTTP verbosos).
String formatErrorMessage(Object error) {
  if (error is TimeoutException) {
    return 'Tempo esgotado na conexão. Tente novamente.';
  }

  var text = error.toString().trim();
  text = text.replaceFirst(RegExp(r'^[A-Za-z_]*Exception:\s*'), '');

  // Corta blocos técnicos que costumam trazer URLs enormes do YouTube.
  final lines = text
      .split(RegExp(r'\r?\n'))
      .map((line) => line.trim())
      .where((line) =>
          line.isNotEmpty &&
          !line.startsWith('Request:') &&
          !line.startsWith('Response:'))
      .toList();

  var summary = lines.isNotEmpty ? lines.first : text;
  summary = summary.replaceAll(RegExp(r',?\s*uri=https?://\S+'), '').trim();
  if (summary.length > 160) {
    summary = '${summary.substring(0, 157).trimRight()}…';
  }
  return summary.isEmpty ? 'Erro desconhecido.' : summary;
}
