import 'dart:convert';
import 'dart:io';

/// Versão atual do app Android (sincronize com `pubspec.yaml` e tags do GitHub).
const appVersion = '1.6.0';

/// Repositório no GitHub ("usuario/repositorio"). Deixe vazio para desativar.
const githubRepo = 'Foxy556/yt-downloader';

/// Erro legível para mostrar ao usuário quando a atualização falha.
class UpdateError implements Exception {
  const UpdateError(this.message);

  final String message;

  @override
  String toString() => message;
}

class MobileReleaseInfo {
  const MobileReleaseInfo({
    required this.version,
    required this.tag,
    required this.notes,
    required this.apkUrl,
    required this.apkName,
  });

  final String version;
  final String tag;
  final String notes;
  final String? apkUrl;
  final String? apkName;
}

List<int> _parseVersion(String text) {
  final matches = RegExp(r'\d+').allMatches(text.trim());
  return matches.take(4).map((m) => int.parse(m.group(0)!)).toList();
}

bool isNewerVersion(String latest, String current) {
  final a = _parseVersion(latest);
  final b = _parseVersion(current);
  if (a.isEmpty || b.isEmpty) return false;
  final len = a.length > b.length ? a.length : b.length;
  for (var i = 0; i < len; i++) {
    final va = i < a.length ? a[i] : 0;
    final vb = i < b.length ? b[i] : 0;
    if (va != vb) return va > vb;
  }
  return false;
}

Future<MobileReleaseInfo?> checkForMobileUpdate() async {
  if (githubRepo.trim().isEmpty) return null;
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 15);
  try {
    final uri = Uri.parse('https://api.github.com/repos/$githubRepo/releases/latest');
    final req = await client.getUrl(uri);
    req.headers.set(HttpHeaders.userAgentHeader, 'YTDownloaderMobile-Updater');
    req.headers.set(HttpHeaders.acceptHeader, 'application/vnd.github+json');
    final res = await req.close();

    // 404 = repositório sem nenhuma release publicada ainda.
    if (res.statusCode == 404) return null;
    if (res.statusCode == 403) {
      throw const UpdateError('Limite de consultas ao GitHub atingido. Tente mais tarde.');
    }
    if (res.statusCode != 200) {
      throw UpdateError('O GitHub respondeu HTTP ${res.statusCode}.');
    }

    final body = await res.transform(utf8.decoder).join();
    final data = jsonDecode(body) as Map<String, dynamic>;
    final tag = (data['tag_name'] as String? ?? '').trim();
    final version = tag.replaceFirst(RegExp(r'^[vV]'), '');
    if (!isNewerVersion(version, appVersion)) return null;

    final assets = (data['assets'] as List<dynamic>? ?? []).cast<Map<String, dynamic>>();
    Map<String, dynamic>? apk;
    for (final a in assets) {
      final name = (a['name'] as String? ?? '').toLowerCase();
      if (name.endsWith('.apk')) {
        apk = a;
        break;
      }
    }

    return MobileReleaseInfo(
      version: version,
      tag: tag,
      notes: data['body'] as String? ?? '',
      apkUrl: apk?['browser_download_url'] as String?,
      apkName: apk?['name'] as String?,
    );
  } finally {
    client.close();
  }
}

/// Baixa o APK da release para [destPath], informando o progresso (0..1).
Future<File> downloadApk(
  String url,
  String destPath, {
  void Function(double? progress)? onProgress,
}) async {
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 30);
  final target = File(destPath);
  final partial = File('$destPath.part');
  try {
    final req = await client.getUrl(Uri.parse(url));
    req.headers.set(HttpHeaders.userAgentHeader, 'YTDownloaderMobile-Updater');
    final res = await req.close();
    if (res.statusCode != 200) {
      throw UpdateError('Falha ao baixar o APK (HTTP ${res.statusCode}).');
    }

    final total = res.contentLength;
    final sink = partial.openWrite();
    var received = 0;
    onProgress?.call(total > 0 ? 0 : null);
    await for (final chunk in res) {
      sink.add(chunk);
      received += chunk.length;
      if (total > 0) onProgress?.call(received / total);
    }
    await sink.flush();
    await sink.close();

    if (await target.exists()) await target.delete();
    return await partial.rename(destPath);
  } on UpdateError {
    rethrow;
  } catch (e) {
    throw UpdateError('Não foi possível baixar a atualização: $e');
  } finally {
    client.close();
    if (await partial.exists()) await partial.delete();
  }
}
