import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:yt_downloader_mobile/models.dart';
import 'package:yt_downloader_mobile/utils.dart';

void main() {
  group('formatBytes', () {
    test('valores nulos ou zero', () {
      expect(formatBytes(null), '—');
      expect(formatBytes(0), '—');
    });

    test('unidades', () {
      expect(formatBytes(512), '512 B');
      expect(formatBytes(2048), '2.0 KB');
      expect(formatBytes(1536), '1.5 KB');
      expect(formatBytes(5 * 1024 * 1024), '5.0 MB');
      expect(formatBytes(3 * 1024 * 1024 * 1024), '3.0 GB');
    });
  });

  group('formatDuration', () {
    test('curta e longa', () {
      expect(formatDuration(Duration.zero), '—');
      expect(formatDuration(const Duration(seconds: 59)), '0:59');
      expect(formatDuration(const Duration(minutes: 3, seconds: 7)), '3:07');
      expect(
        formatDuration(const Duration(hours: 1, minutes: 2, seconds: 5)),
        '1:02:05',
      );
    });
  });

  group('sanitizeFileName', () {
    test('remove caracteres inválidos', () {
      expect(sanitizeFileName('a/b:c*d?'), 'a b c d');
      expect(sanitizeFileName('   '), 'video');
    });

    test('limita o tamanho', () {
      final name = sanitizeFileName('x' * 200);
      expect(name.length, lessThanOrEqualTo(90));
    });
  });

  group('isProbablyUrl', () {
    test('detecta http e https', () {
      expect(isProbablyUrl('https://youtu.be/abc'), isTrue);
      expect(isProbablyUrl('HTTP://youtube.com'), isTrue);
      expect(isProbablyUrl('nao e url'), isFalse);
      expect(isProbablyUrl(''), isFalse);
    });
  });

  group('formatSpeed', () {
    test('zero e valores', () {
      expect(formatSpeed(0), '—');
      expect(formatSpeed(512 * 1024), '512 KB/s');
      expect(formatSpeed(2.5 * 1024 * 1024), '2.5 MB/s');
    });
  });

  test('formatDate', () {
    expect(formatDate(DateTime(2026, 3, 5, 9, 7)), '05/03/2026 09:07');
  });

  group('formatErrorMessage', () {
    test('resume erros verbosos e remove URLs longas', () {
      final raw = Exception(
        'FatalFailureException: Falha HTTP.\n'
        'Request: GET https://rr14---sn-pmcg-bg0s.googlevideo.com/videoplayback?very=long\n'
        'Response: (403)',
      );
      expect(formatErrorMessage(raw), 'FatalFailureException: Falha HTTP.');

      expect(
        formatErrorMessage('ClientException: Conexão encerrada, uri=https://youtube.com/watch?v=123'),
        'Conexão encerrada',
      );
      expect(
        formatErrorMessage(TimeoutException('timeout')),
        'Tempo esgotado na conexão. Tente novamente.',
      );
    });
  });

  group('CancelToken', () {
    test('dispara listener imediatamente quando cancelado', () {
      final token = CancelToken();
      var calls = 0;
      token.addListener(() => calls++);
      expect(calls, 0);

      token.cancel();
      token.cancel();
      expect(token.isCancelled, isTrue);
      expect(calls, 1);

      token.addListener(() => calls++);
      expect(calls, 2);
    });
  });
}
