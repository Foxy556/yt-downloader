import 'package:flutter/material.dart';

import 'pages/download_page.dart';
import 'pages/history_page.dart';
import 'storage.dart';
import 'updater.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final store = await AppStore.load();
  runApp(YtDownloaderApp(store: store));
}

class YtDownloaderApp extends StatelessWidget {
  const YtDownloaderApp({super.key, required this.store});

  final AppStore store;

  @override
  Widget build(BuildContext context) {
    const seed = Color(0xFFE03131);
    return MaterialApp(
      title: 'YT Downloader',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(colorSchemeSeed: seed, useMaterial3: true),
      darkTheme: ThemeData(
        colorSchemeSeed: seed,
        useMaterial3: true,
        brightness: Brightness.dark,
      ),
      home: HomeShell(store: store),
    );
  }
}

class HomeShell extends StatefulWidget {
  const HomeShell({super.key, required this.store});

  final AppStore store;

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

  Future<void> _checkUpdate({required bool silent}) async {
    if (githubRepo.trim().isEmpty) {
      if (!silent && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Configure githubRepo em updater.dart para ativar atualizações.')),
        );
      }
      return;
    }
    try {
      final info = await checkForMobileUpdate();
      if (!mounted) return;
      if (info == null) {
        if (!silent) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Você já está na versão mais recente (v$appVersion).')),
          );
        }
        return;
      }
      final install = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: Text('Atualização v${info.version}'),
          content: Text(info.notes.isEmpty ? 'Nova versão disponível no GitHub.' : info.notes),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Depois')),
            FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Baixar APK')),
          ],
        ),
      );
      if (install == true && info.apkUrl != null) {
        await downloadAndInstallApk(
          info.apkUrl!,
          '${widget.store.downloadDir}/${info.apkName ?? "update.apk"}',
        );
      }
    } catch (_) {
      // ignora em checagem silenciosa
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
