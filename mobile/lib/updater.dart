import 'dart:convert';
import 'dart:io';

import 'package:open_filex/open_filex.dart';

/// Versão atual do app Android (sincronize com `pubspec.yaml` e tags do GitHub).
const appVersion = '1.0.0';

/// Repositório no GitHub ("usuario/repositorio"). Deixe vazio para desativar.
const githubRepo = '';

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
    if (res.statusCode != 200) return null;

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

Future<void> downloadAndInstallApk(String apkUrl, String destPath) async {
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 30);
  try {
    final req = await client.getUrl(Uri.parse(apkUrl));
    req.headers.set(HttpHeaders.userAgentHeader, 'YTDownloaderMobile-Updater');
    final res = await req.close();
    if (res.statusCode != 200) {
      throw HttpException('HTTP ${res.statusCode} ao baixar APK');
    }
    final file = File(destPath);
    final sink = file.openWrite();
    await res.pipe(sink);
    await OpenFilex.open(file.path);
  } finally {
    client.close();
  }
}
