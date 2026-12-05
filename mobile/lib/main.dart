import 'package:flutter/material.dart';
import 'package:open_filex/open_filex.dart';

import 'intro.dart';
import 'pages/download_page.dart';
import 'pages/history_page.dart';
import 'pages/theme_sheet.dart';
import 'storage.dart';
import 'theme.dart';
import 'updater.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final store = await AppStore.load();
  final theme = await ThemeController.load();
  runApp(YtDownloaderApp(store: store, theme: theme));
}

class YtDownloaderApp extends StatelessWidget {
  const YtDownloaderApp({super.key, required this.store, required this.theme});

  final AppStore store;
  final ThemeController theme;

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: theme,
      builder: (context, _) => MaterialApp(
        title: 'YT Downloader',
        debugShowCheckedModeBanner: false,
        theme: theme.themeFor(Brightness.light),
        darkTheme: theme.themeFor(Brightness.dark),
        themeMode: theme.themeMode,
        home: IntroGate(child: HomeShell(store: store, theme: theme)),
      ),
    );
  }
}

class HomeShell extends StatefulWidget {
  const HomeShell({super.key, required this.store, required this.theme});

  final AppStore store;
  final ThemeController theme;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _index = 0;

  @override
  void initState() {
    super.initState();
    _checkUpdate(silent: true);
  }

  void _toast(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(message)));
  }

  Future<void> _checkUpdate({required bool silent}) async {
    if (githubRepo.trim().isEmpty) {
      if (!silent) {
        _toast('Configure githubRepo em updater.dart para ativar atualizações.');
      }
      return;
    }
    try {
      final info = await checkForMobileUpdate(force: !silent);
      if (!mounted) return;
      if (info == null) {
        if (!silent) _toast('Você já está na versão mais recente (v$appVersion).');
        return;
      }
      final install = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          icon: const Icon(Icons.system_update_outlined),
          title: Text('Atualização v${info.version}'),
          content: SingleChildScrollView(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text('Instalada: v$appVersion   →   Nova: v${info.version}'),
                const SizedBox(height: 12),
                Text(info.notes.isEmpty
                    ? 'Nova versão disponível no GitHub.'
                    : info.notes),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('Depois'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('Baixar APK'),
            ),
          ],
        ),
      );
      if (install == true && info.apkUrl != null) {
        await _downloadAndInstall(info);
      }
    } on UpdateError catch (e) {
      if (!silent) _toast(e.message);
    } catch (_) {
      // Checagem silenciosa: ignora falhas de rede.
    }
  }

  Future<void> _downloadAndInstall(MobileReleaseInfo info) async {
    final name = info.apkName ?? 'yt-downloader-${info.version}.apk';
    final target = '${widget.store.downloadDir}/$name';
    final progress = ValueNotifier<double?>(null);
    var dialogOpen = true;

    showDialog<void>(
      context: context,
      barrierDismissible: false,
      builder: (ctx) => PopScope(
        canPop: false,
        child: AlertDialog(
          title: Text('Baixando v${info.version}'),
          content: ValueListenableBuilder<double?>(
            valueListenable: progress,
            builder: (_, value, child) => Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('O instalador abrirá ao terminar.'),
                const SizedBox(height: 16),
                LinearProgressIndicator(value: value),
                const SizedBox(height: 8),
                Text(
                  value == null
                      ? 'Aguarde…'
                      : '${(value * 100).toStringAsFixed(0)}%',
                  style: Theme.of(ctx).textTheme.bodySmall,
                ),
              ],
            ),
          ),
        ),
      ),
    );

    try {
      final file = await downloadApk(
        info.apkUrl!,
        target,
        onProgress: (value) => progress.value = value,
      );
      if (dialogOpen && mounted) {
        Navigator.of(context, rootNavigator: true).pop();
        dialogOpen = false;
      }
      final result = await OpenFilex.open(file.path);
      if (result.type != ResultType.done) {
        _toast('Não foi possível abrir o instalador: ${result.message}');
      }
    } on UpdateError catch (e) {
      if (dialogOpen && mounted) {
        Navigator.of(context, rootNavigator: true).pop();
        dialogOpen = false;
      }
      _toast(e.message);
    } catch (e) {
      if (dialogOpen && mounted) {
        Navigator.of(context, rootNavigator: true).pop();
        dialogOpen = false;
      }
      _toast('Falha ao atualizar: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        titleSpacing: 16,
        title: const Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.download_for_offline_outlined),
            SizedBox(width: 8),
            Text('YT Downloader', style: TextStyle(fontWeight: FontWeight.w600)),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Tema',
            icon: const Icon(Icons.palette_outlined),
            onPressed: () => showThemeSheet(context, widget.theme),
          ),
          IconButton(
            tooltip: 'Verificar atualizações',
            icon: const Icon(Icons.system_update_outlined),
            onPressed: () => _checkUpdate(silent: false),
          ),
        ],
      ),
      body: SafeArea(
        child: IndexedStack(
          index: _index,
          children: [
            DownloadPage(store: widget.store),
            // Reconstrói o histórico sempre que ele muda.
            AnimatedBuilder(
              animation: widget.store,
              builder: (context, _) => HistoryPage(store: widget.store),
            ),
          ],
        ),
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (index) => setState(() => _index = index),
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.download_outlined),
            selectedIcon: Icon(Icons.download),
            label: 'Baixar',
          ),
          NavigationDestination(
            icon: Icon(Icons.history_outlined),
            selectedIcon: Icon(Icons.history),
            label: 'Histórico',
          ),
        ],
      ),
    );
  }
}
