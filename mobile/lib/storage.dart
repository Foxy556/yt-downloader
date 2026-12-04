import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Um download concluído, guardado no histórico local.
class HistoryEntry {
  HistoryEntry({
    required this.title,
    required this.author,
    required this.path,
    required this.url,
    required this.thumbnail,
    required this.date,
    required this.bytes,
  });

  final String title;
  final String author;
  final String path;
  final String url;
  final String thumbnail;
  final DateTime date;
  final int bytes;

  Map<String, dynamic> toJson() => {
        'title': title,
        'author': author,
        'path': path,
        'url': url,
        'thumbnail': thumbnail,
        'date': date.toIso8601String(),
        'bytes': bytes,
      };

  static HistoryEntry fromJson(Map<String, dynamic> json) => HistoryEntry(
        title: json['title'] as String? ?? 'Sem título',
        author: json['author'] as String? ?? '',
        path: json['path'] as String? ?? '',
        url: json['url'] as String? ?? '',
        thumbnail: json['thumbnail'] as String? ?? '',
        date: DateTime.tryParse(json['date'] as String? ?? '') ?? DateTime.now(),
        bytes: (json['bytes'] as num?)?.toInt() ?? 0,
      );
}

/// Armazenamento local (histórico + preferências) via `shared_preferences`.
class AppStore extends ChangeNotifier {
  AppStore._(this._prefs, this._history, this.audioOnly, this.maxHeight, this.downloadDir);

  static const _historyKey = 'history_v1';
  static const _audioKey = 'audio_only';
  static const _heightKey = 'max_height';

  final SharedPreferences _prefs;
  final List<HistoryEntry> _history;
  final String downloadDir;

  bool audioOnly;
  int? maxHeight;

  List<HistoryEntry> get history => List.unmodifiable(_history);

  static Future<AppStore> load() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(_historyKey);
    final history = <HistoryEntry>[];
    if (raw != null && raw.isNotEmpty) {
      try {
        final decoded = jsonDecode(raw) as List<dynamic>;
        for (final item in decoded) {
          history.add(HistoryEntry.fromJson(item as Map<String, dynamic>));
        }
      } catch (_) {
        // histórico corrompido: começa vazio
      }
    }

    final downloadDir = await _resolveDownloadDirectory();

    return AppStore._(
      prefs,
      history,
      prefs.getBool(_audioKey) ?? false,
      prefs.getInt(_heightKey),
      downloadDir,
    );
  }

  static Future<String> _resolveDownloadDirectory() async {
    Directory base;
    try {
      base = await getExternalStorageDirectory() ??
          await getApplicationDocumentsDirectory();
    } catch (_) {
      base = await getApplicationDocumentsDirectory();
    }
    final dir = Directory('${base.path}/YTDownloader');
    if (!await dir.exists()) {
      await dir.create(recursive: true);
    }
    return dir.path;
  }

  Future<void> saveSettings({required bool audioOnly, int? maxHeight}) async {
    this.audioOnly = audioOnly;
    this.maxHeight = maxHeight;
    await _prefs.setBool(_audioKey, audioOnly);
    if (maxHeight == null) {
      await _prefs.remove(_heightKey);
    } else {
      await _prefs.setInt(_heightKey, maxHeight);
    }
  }

  Future<void> addHistory(HistoryEntry entry) async {
    _history.insert(0, entry);
    if (_history.length > 200) _history.removeLast();
    notifyListeners();
    await _persistHistory();
  }

  Future<void> removeHistory(HistoryEntry entry) async {
    _history.removeWhere(
      (item) => item.path == entry.path && item.date == entry.date,
    );
    notifyListeners();
    await _persistHistory();
  }

  Future<void> clearHistory() async {
    _history.clear();
    notifyListeners();
    await _persistHistory();
  }

  Future<void> _persistHistory() async {
    final data = jsonEncode(_history.map((item) => item.toJson()).toList());
    await _prefs.setString(_historyKey, data);
  }
}
