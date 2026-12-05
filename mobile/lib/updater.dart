import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:shared_preferences/shared_preferences.dart';

/// Versão atual do app Android (sincronize com `pubspec.yaml` e tags do GitHub).
const appVersion = '1.6.1';

/// Repositório no GitHub ("usuario/repositorio"). Deixe vazio para desativar.
const githubRepo = 'Foxy556/yt-downloader';

/// O GitHub só aceita 60 consultas por hora sem autenticação, então a checagem
/// guarda a última resposta no aparelho e usa requisições condicionais:
/// - uma resposta 304 ("nada mudou") não consome o limite;
/// - checagens automáticas reaproveitam o resultado salvo por até 3 h;
/// - dois cliques seguidos não geram duas consultas;
/// - depois de um 403/429, espera uma hora antes de tentar de novo.
const autoCacheMaxAge = Duration(hours: 3);
const minRequestGap = Duration(seconds: 45);
const rateLimitBackoff = Duration(hours: 1);

const _cacheKey = 'update_cache_v1';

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
    this.stale = false,
  });

  final String version;
  final String tag;
  final String notes;
  final String? apkUrl;
  final String? apkName;

  /// True quando veio do cache porque o GitHub não respondeu agora.
  final bool stale;

  MobileReleaseInfo copyWith({bool? stale}) => MobileReleaseInfo(
        version: version,
        tag: tag,
        notes: notes,
        apkUrl: apkUrl,
        apkName: apkName,
        stale: stale ?? this.stale,
      );

  Map<String, dynamic> toJson() => {
        'version': version,
        'tag': tag,
        'notes': notes,
        'apkUrl': apkUrl,
        'apkName': apkName,
      };

  static MobileReleaseInfo? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final version = raw['version']?.toString() ?? '';
    if (version.isEmpty) return null;
    return MobileReleaseInfo(
      version: version,
      tag: raw['tag']?.toString() ?? '',
      notes: raw['notes']?.toString() ?? '',
      apkUrl: raw['apkUrl']?.toString(),
      apkName: raw['apkName']?.toString(),
    );
  }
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

// ---------------------------------------------------------------------------
// Cache da última consulta (ETag + última release vista)
// ---------------------------------------------------------------------------

class _CacheEntry {
  _CacheEntry({
    required this.checkedAt,
    required this.etag,
    required this.lastModified,
    required this.release,
    required this.blockedUntil,
  });

  final DateTime checkedAt;
  final String? etag;
  final String? lastModified;
  final MobileReleaseInfo? release;
  final DateTime? blockedUntil;

  static _CacheEntry empty() => _CacheEntry(
        checkedAt: DateTime.fromMillisecondsSinceEpoch(0),
        etag: null,
        lastModified: null,
        release: null,
        blockedUntil: null,
      );

  _CacheEntry copyWith({
    DateTime? checkedAt,
    String? etag,
    String? lastModified,
    MobileReleaseInfo? release,
    DateTime? blockedUntil,
  }) =>
      _CacheEntry(
        checkedAt: checkedAt ?? this.checkedAt,
        etag: etag ?? this.etag,
        lastModified: lastModified ?? this.lastModified,
        release: release ?? this.release,
        blockedUntil: blockedUntil ?? this.blockedUntil,
      );

  Map<String, dynamic> toJson() => {
        'checkedAt': checkedAt.millisecondsSinceEpoch,
        'etag': etag,
        'lastModified': lastModified,
        'release': release?.toJson(),
        'blockedUntil': blockedUntil?.millisecondsSinceEpoch,
      };
}

DateTime? _dateFrom(Object? raw) {
  final value = raw is num ? raw.toInt() : int.tryParse('${raw ?? ''}');
  if (value == null || value <= 0) return null;
  return DateTime.fromMillisecondsSinceEpoch(value);
}

Future<_CacheEntry> _readCache(String repo) async {
  try {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(_cacheKey);
    if (raw == null || raw.isEmpty) return _CacheEntry.empty();
    final all = jsonDecode(raw);
    if (all is! Map) return _CacheEntry.empty();
    final entry = all[repo];
    if (entry is! Map) return _CacheEntry.empty();
    return _CacheEntry(
      checkedAt: _dateFrom(entry['checkedAt']) ??
          DateTime.fromMillisecondsSinceEpoch(0),
      etag: entry['etag']?.toString(),
      lastModified: entry['lastModified']?.toString(),
      release: MobileReleaseInfo.fromJson(entry['release']),
      blockedUntil: _dateFrom(entry['blockedUntil']),
    );
  } catch (_) {
    return _CacheEntry.empty(); // cache é otimização: falhar aqui não impede checar
  }
}

Future<void> _writeCache(String repo, _CacheEntry entry) async {
  try {
    final prefs = await SharedPreferences.getInstance();
    Map<String, dynamic> all = {};
    final raw = prefs.getString(_cacheKey);
    if (raw != null && raw.isNotEmpty) {
      final decoded = jsonDecode(raw);
      if (decoded is Map) all = decoded.map((k, v) => MapEntry('$k', v));
    }
    all[repo] = entry.toJson();
    await prefs.setString(_cacheKey, jsonEncode(all));
  } catch (_) {
    // sem cache: a próxima checagem só gasta uma consulta a mais
  }
}

MobileReleaseInfo _parseRelease(Map<String, dynamic> data) {
  final tag = (data['tag_name'] as String? ?? data['name'] as String? ?? '').trim();
  final version = tag.replaceFirst(RegExp(r'^[vV]'), '');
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
}

/// Última release publicada, reaproveitando o cache quando possível.
Future<MobileReleaseInfo> _latestRelease({bool force = false}) async {
  final repo = githubRepo.trim();
  final now = DateTime.now();
  final entry = await _readCache(repo);
  final cached = entry.release;
  final blockedUntil = entry.blockedUntil;

  if (cached != null) {
    final age = now.difference(entry.checkedAt);
    if (!force && age < autoCacheMaxAge) return cached;
    if (age < minRequestGap) return cached;
  }

  if (blockedUntil != null && now.isBefore(blockedUntil)) {
    if (cached != null) return cached.copyWith(stale: true);
    final minutes = blockedUntil.difference(now).inMinutes + 1;
    throw UpdateError(
      'O GitHub limitou as consultas por agora. Tente de novo em ~$minutes min.',
    );
  }

  final client = HttpClient()..connectionTimeout = const Duration(seconds: 15);
  try {
    final uri = Uri.parse('https://api.github.com/repos/$repo/releases/latest');
    final req = await client.getUrl(uri);
    req.headers.set(HttpHeaders.userAgentHeader, 'YTDownloaderMobile-Updater');
    req.headers.set(HttpHeaders.acceptHeader, 'application/vnd.github+json');
    if (entry.etag != null) {
      req.headers.set(HttpHeaders.ifNoneMatchHeader, entry.etag!);
    }
    if (entry.lastModified != null) {
      req.headers.set(HttpHeaders.ifModifiedSinceHeader, entry.lastModified!);
    }
    final res = await req.close();

    if (res.statusCode == 304 && cached != null) {
      // Nada mudou desde a última checagem: resposta mais barata possível.
      await _writeCache(repo, entry.copyWith(checkedAt: now));
      return cached;
    }
    if (res.statusCode == 404) {
      throw const UpdateError(
        'Nenhuma release encontrada no GitHub (ou o repositório não existe).',
      );
    }
    if (res.statusCode == 403 || res.statusCode == 429) {
      final blocked = now.add(rateLimitBackoff);
      await _writeCache(repo, entry.copyWith(blockedUntil: blocked));
      if (cached != null) return cached.copyWith(stale: true);
      throw const UpdateError(
        'O GitHub limitou as consultas por agora. Tente de novo em ~1 hora.',
      );
    }
    if (res.statusCode != 200) {
      if (cached != null) return cached.copyWith(stale: true);
      throw UpdateError('O GitHub respondeu HTTP ${res.statusCode}.');
    }

    final body = await res.transform(utf8.decoder).join();
    final data = jsonDecode(body);
    if (data is! Map<String, dynamic>) {
      if (cached != null) return cached.copyWith(stale: true);
      throw const UpdateError('Resposta inesperada do GitHub.');
    }
    final release = _parseRelease(data);
    if (release.version.isEmpty) {
      if (cached != null) return cached.copyWith(stale: true);
      throw const UpdateError('Resposta inesperada do GitHub.');
    }
    await _writeCache(
      repo,
      _CacheEntry(
        checkedAt: now,
        etag: res.headers.value(HttpHeaders.etagHeader),
        lastModified: res.headers.value(HttpHeaders.lastModifiedHeader),
        release: release,
        blockedUntil: null,
      ),
    );
    return release;
  } on UpdateError {
    rethrow;
  } on SocketException {
    if (cached != null) return cached.copyWith(stale: true);
    throw const UpdateError('Sem conexão com o GitHub.');
  } on TimeoutException {
    if (cached != null) return cached.copyWith(stale: true);
    throw const UpdateError('O GitHub demorou demais para responder.');
  } on FormatException {
    if (cached != null) return cached.copyWith(stale: true);
    throw const UpdateError('Resposta inesperada do GitHub.');
  } finally {
    client.close();
  }
}

/// Retorna a release mais nova, ou `null` se o app já está atualizado.
///
/// `force` (clique no botão) ignora o cache de tempo, mas continua usando
/// requisição condicional. Se o GitHub estiver bloqueado por limite e não houver
/// novidade, avisa que a checagem não pôde ser feita em vez de dizer que o app
/// já está atualizado.
Future<MobileReleaseInfo?> checkForMobileUpdate({bool force = false}) async {
  if (githubRepo.trim().isEmpty) return null;
  final release = await _latestRelease(force: force);
  if (isNewerVersion(release.version, appVersion)) return release;
  if (release.stale) {
    throw UpdateError(
      'Não foi possível consultar o GitHub agora (limite de consultas ou sem '
      'conexão). A última checagem salva encontrou a v${release.version}.',
    );
  }
  return null;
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
