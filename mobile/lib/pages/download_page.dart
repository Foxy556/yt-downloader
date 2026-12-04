import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:open_filex/open_filex.dart';

import '../downloader.dart';
import '../models.dart';
import '../storage.dart';
import '../utils.dart';
import '../widgets.dart';

class DownloadPage extends StatefulWidget {
  const DownloadPage({super.key, required this.store});

  final AppStore store;

  @override
  State<DownloadPage> createState() => _DownloadPageState();
}

class _DownloadPageState extends State<DownloadPage> {
  final DownloaderService _service = DownloaderService();
  final TextEditingController _urlController = TextEditingController();
  final List<QueueItem> _queue = [];

  MediaInfo? _info;
  ({String title, int count})? _playlist;
  bool _analyzing = false;
  bool _downloading = false;
  bool _queueRunning = false;
  DownloadProgress? _progress;
  CancelToken? _token;

  bool get _audioOnly => widget.store.audioOnly;
  int? get _maxHeight => widget.store.maxHeight;
  bool get _busy => _downloading || _queueRunning;

  @override
  void dispose() {
    _urlController.dispose();
    super.dispose();
  }

  // ------------------------------------------------------------------ ações

  Future<void> _paste() async {
    final data = await Clipboard.getData(Clipboard.kTextPlain);
    final text = data?.text?.trim();
    if (text == null || text.isEmpty) {
      _snack('A área de transferência está vazia.');
      return;
    }
    setState(() => _urlController.text = text);
  }

  Future<void> _analyze() async {
    final url = _urlController.text.trim();
    if (!isProbablyUrl(url)) {
      _snack('Informe um link válido do YouTube.');
      return;
    }
    setState(() {
      _analyzing = true;
      _info = null;
      _playlist = null;
    });
    try {
      if (isPlaylistUrl(url)) {
        final playlist = await _service.fetchPlaylistInfo(url);
        if (!mounted) return;
        setState(() => _playlist = playlist);
        return;
      }
      final info = await _service.fetchInfo(url);
      if (!mounted) return;
      setState(() => _info = info);
    } catch (error) {
      if (!mounted) return;
      _snack('Não foi possível analisar: ${_friendly(error)}');
    } finally {
      if (mounted) setState(() => _analyzing = false);
    }
  }

  Future<void> _startDownload() async {
    final url = _urlController.text.trim();
    if (!isProbablyUrl(url)) {
      _snack('Informe um link válido do YouTube.');
      return;
    }
    if (_busy) return;
    if (isPlaylistUrl(url)) {
      await _loadPlaylistToQueue(url);
      return;
    }

    final token = CancelToken();
    setState(() {
      _downloading = true;
      _token = token;
      _progress = null;
    });

    try {
      final result = await _service.download(
        url: url,
        audioOnly: _audioOnly,
        maxHeight: _maxHeight,
        outDir: widget.store.downloadDir,
        token: token,
        onProgress: (progress) {
          if (mounted) setState(() => _progress = progress);
        },
      );
      await _saveHistory(url, result);
      if (!mounted) return;
      _snack(
        'Salvo: ${result.path.split('/').last}',
        action: SnackBarAction(
          label: 'Abrir',
          onPressed: () => OpenFilex.open(result.path),
        ),
      );
    } on DownloadCancelled {
      if (mounted) _snack('Download cancelado.');
    } catch (error) {
      if (mounted) _snack('Falhou: ${_friendly(error)}');
    } finally {
      if (mounted) {
        setState(() {
          _downloading = false;
          _token = null;
        });
      }
    }
  }

  Future<void> _addToQueue() async {
    final url = _urlController.text.trim();
    if (!isProbablyUrl(url)) {
      _snack('Informe um link válido do YouTube.');
      return;
    }
    if (isPlaylistUrl(url)) {
      await _loadPlaylistToQueue(url);
      return;
    }
    if (_queue.any((item) => item.url == url)) {
      _snack('Esse link já está na fila.');
      return;
    }
    setState(() => _queue.add(QueueItem(url, title: _info?.title)));
  }

  Future<void> _loadPlaylistToQueue(String url) async {
    setState(() => _analyzing = true);
    ({String title, List<QueueItem> items}) data;
    try {
      data = await _service.fetchPlaylistVideos(url);
    } catch (error) {
      if (mounted) _snack('Erro na playlist: ${_friendly(error)}');
      return;
    } finally {
      if (mounted) setState(() => _analyzing = false);
    }
    if (!mounted) return;
    if (data.items.isEmpty) {
      _snack('Nenhum vídeo encontrado nesta playlist.');
      return;
    }

    try {
      var chosenAudioOnly = _audioOnly;
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (ctx) => StatefulBuilder(
          builder: (ctx, setDlgState) => AlertDialog(
            title: Text(data.title, maxLines: 2, overflow: TextOverflow.ellipsis),
            content: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text('${data.items.length} vídeo(s) encontrado(s). Escolha o formato para baixar todos:'),
                const SizedBox(height: 14),
                SegmentedButton<bool>(
                  showSelectedIcon: false,
                  segments: const [
                    ButtonSegment(value: false, icon: Icon(Icons.videocam_outlined), label: Text('MP4')),
                    ButtonSegment(value: true, icon: Icon(Icons.audiotrack_outlined), label: Text('M4A')),
                  ],
                  selected: {chosenAudioOnly},
                  onSelectionChanged: (sel) => setDlgState(() => chosenAudioOnly = sel.first),
                ),
              ],
            ),
            actions: [
              TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancelar')),
              FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Adicionar e baixar')),
            ],
          ),
        ),
      );

      if (confirmed != true || !mounted) return;
      await widget.store.saveSettings(audioOnly: chosenAudioOnly, maxHeight: _maxHeight);

      var added = 0;
      setState(() {
        for (final item in data.items) {
          if (!_queue.any((q) => q.url == item.url)) {
            _queue.add(item);
            added++;
          }
        }
      });
      if (added == 0) {
        _snack('Esses vídeos já estão na fila.');
        return;
      }
      _snack('$added vídeo(s) adicionados à fila — ${chosenAudioOnly ? 'M4A' : 'MP4'}.');
      await _runQueue();
    } catch (error) {
      if (mounted) _snack('Erro na playlist: ${_friendly(error)}');
    }
  }

  Future<void> _runQueue() async {
    if (_busy) return;
    final pending = _queue
        .where((item) =>
            item.status == QueueStatus.waiting || item.status == QueueStatus.failed)
        .toList();
    if (pending.isEmpty) {
      _snack('A fila está vazia.');
      return;
    }

    setState(() => _queueRunning = true);
    var failures = 0;

    for (final item in pending) {
      if (!mounted) return;
      setState(() {
        item.status = QueueStatus.running;
        _progress = null;
      });

      final token = CancelToken();
      _token = token;
      try {
        final info = item.title == null ? await _service.fetchInfo(item.url) : null;
        item.title ??= info?.title;
        if (mounted) setState(() {});

        final result = await _service.download(
          url: item.url,
          audioOnly: _audioOnly,
          maxHeight: _maxHeight,
          outDir: widget.store.downloadDir,
          token: token,
          onProgress: (progress) {
            if (mounted) setState(() => _progress = progress);
          },
        );
        await _saveHistory(item.url, result);
        item.status = QueueStatus.done;
      } on DownloadCancelled {
        item.status = QueueStatus.cancelled;
        if (mounted) setState(() {});
        break;
      } catch (error) {
        item.status = QueueStatus.failed;
        item.error = _friendly(error);
        failures++;
      }
      if (mounted) setState(() {});
    }

    if (!mounted) return;
    setState(() {
      _queueRunning = false;
      _token = null;
      _progress = null;
    });
    _snack(failures == 0
        ? 'Fila concluída.'
        : 'Fila concluída com $failures falha(s).');
  }

  Future<void> _saveHistory(String url, DownloadResult result) async {
    final info = _info;
    await widget.store.addHistory(
      HistoryEntry(
        title: result.title,
        author: info?.author ?? '',
        path: result.path,
        url: url,
        thumbnail: info?.thumbnailUrl ?? '',
        date: DateTime.now(),
        bytes: result.bytes,
      ),
    );
  }

  void _cancel() {
    _token?.cancel();
    _snack('Cancelando…');
  }

  void _snack(String message, {SnackBarAction? action}) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(message), action: action));
  }

  String _friendly(Object error) => formatErrorMessage(error);

  // -------------------------------------------------------------------- UI

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
      children: [
        _buildUrlCard(theme),
        if (_info != null) ...[
          const SizedBox(height: 12),
          _buildInfoCard(theme, _info!),
        ],
        if (_playlist != null) ...[
          const SizedBox(height: 12),
          _buildPlaylistCard(theme, _playlist!),
        ],
        const SizedBox(height: 12),
        _buildOptionsCard(theme),
        const SizedBox(height: 12),
        _buildActionCard(theme),
        if (_queue.isNotEmpty) ...[
          const SizedBox(height: 12),
          _buildQueueCard(theme),
        ],
        const SizedBox(height: 16),
        Text(
          'Os arquivos são salvos na pasta do app:\n${widget.store.downloadDir}',
          style: theme.textTheme.bodySmall
              ?.copyWith(color: theme.colorScheme.outline),
        ),
      ],
    );
  }

  Widget _buildUrlCard(ThemeData theme) {
    return SectionCard(
      title: 'Link do vídeo',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          TextField(
            controller: _urlController,
            keyboardType: TextInputType.url,
            textInputAction: TextInputAction.search,
            autocorrect: false,
            onSubmitted: (_) => _analyze(),
            onChanged: (_) => setState(() {}),
            decoration: const InputDecoration(
              hintText: 'https://www.youtube.com/watch?v=...',
              prefixIcon: Icon(Icons.link),
              border: OutlineInputBorder(),
              isDense: true,
            ),
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: _paste,
                  icon: const Icon(Icons.content_paste, size: 18),
                  label: const Text('Colar'),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                flex: 2,
                child: FilledButton.tonalIcon(
                  onPressed: _analyzing ? null : _analyze,
                  icon: _analyzing
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.search, size: 18),
                  label: Text(_analyzing ? 'Analisando…' : 'Analisar'),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildPlaylistCard(ThemeData theme, ({String title, int count}) playlist) {
    return SectionCard(
      title: 'Playlist',
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.playlist_play, size: 32, color: theme.colorScheme.primary),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  playlist.title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.titleSmall
                      ?.copyWith(fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 4),
                Text(
                  playlist.count > 0
                      ? '${playlist.count} vídeo(s). Toque em Baixar agora para escolher MP4 ou M4A e enfileirar todos.'
                      : 'Toque em Baixar agora para escolher MP4 ou M4A e enfileirar os vídeos.',
                  style: theme.textTheme.bodySmall,
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildInfoCard(ThemeData theme, MediaInfo info) {
    return SectionCard(
      title: 'Vídeo',
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          ClipRRect(
            borderRadius: BorderRadius.circular(10),
            child: Image.network(
              info.thumbnailUrl,
              width: 128,
              height: 72,
              fit: BoxFit.cover,
              errorBuilder: (_, _, _) => Container(
                width: 128,
                height: 72,
                color: theme.colorScheme.surfaceContainerHighest,
                child: const Icon(Icons.movie_outlined),
              ),
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  info.title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.titleSmall
                      ?.copyWith(fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 4),
                Text(
                  info.author,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.bodySmall,
                ),
                const SizedBox(height: 2),
                Text(
                  formatDuration(info.duration),
                  style: theme.textTheme.bodySmall
                      ?.copyWith(color: theme.colorScheme.outline),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildOptionsCard(ThemeData theme) {
    return SectionCard(
      title: 'Formato',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SegmentedButton<bool>(
            showSelectedIcon: false,
            segments: const [
              ButtonSegment(value: false, icon: Icon(Icons.videocam_outlined), label: Text('Vídeo MP4')),
              ButtonSegment(value: true, icon: Icon(Icons.audiotrack_outlined), label: Text('Áudio M4A')),
            ],
            selected: {_audioOnly},
            onSelectionChanged: (selection) async {
              await widget.store.saveSettings(
                audioOnly: selection.first,
                maxHeight: _maxHeight,
              );
              if (mounted) setState(() {});
            },
          ),
          if (!_audioOnly) ...[
            const SizedBox(height: 14),
            DropdownButtonFormField<int?>(
              initialValue: _maxHeight,
              decoration: const InputDecoration(
                labelText: 'Qualidade máxima',
                border: OutlineInputBorder(),
                isDense: true,
              ),
              items: const [
                DropdownMenuItem(value: 360, child: Text('360p (mais leve)')),
                DropdownMenuItem(value: 480, child: Text('480p')),
                DropdownMenuItem(value: 720, child: Text('720p (recomendado)')),
                DropdownMenuItem(value: null, child: Text('Melhor disponível')),
              ],
              onChanged: (value) async {
                await widget.store.saveSettings(audioOnly: _audioOnly, maxHeight: value);
                if (mounted) setState(() {});
              },
            ),
          ],
          const SizedBox(height: 10),
          Text(
            _audioOnly
                ? 'Baixa só o áudio (M4A), sem reencode.'
                : 'Baixa vídeo + áudio na mesma faixa MP4 (até 720p, sem reencode).',
            style: theme.textTheme.bodySmall
                ?.copyWith(color: theme.colorScheme.outline),
          ),
        ],
      ),
    );
  }

  Widget _buildActionCard(ThemeData theme) {
    final progress = _progress;
    final percent = ((progress?.fraction ?? 0) * 100).toStringAsFixed(1);

    return SectionCard(
      title: 'Download',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (_busy) ...[
            LinearProgressIndicator(value: progress?.fraction),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: Text(
                    progress == null
                        ? 'Preparando…'
                        : _queueRunning
                            ? 'Fila • $percent%  •  ${formatSpeed(progress.speedBps)}'
                            : '$percent%  •  ${formatSpeed(progress.speedBps)}',
                    style: theme.textTheme.bodySmall,
                  ),
                ),
                if (progress != null && progress.total > 0)
                  Text(
                    '${formatBytes(progress.received)} / ${formatBytes(progress.total)}',
                    style: theme.textTheme.bodySmall
                        ?.copyWith(color: theme.colorScheme.outline),
                  ),
              ],
            ),
            Align(
              alignment: Alignment.centerRight,
              child: TextButton.icon(
                onPressed: _cancel,
                icon: const Icon(Icons.close, size: 18),
                label: const Text('Cancelar'),
              ),
            ),
          ] else
            Row(
              children: [
                Expanded(
                  flex: 2,
                  child: FilledButton.icon(
                    onPressed: _startDownload,
                    icon: const Icon(Icons.download),
                    label: const Text('Baixar agora'),
                    style: FilledButton.styleFrom(
                      padding: const EdgeInsets.symmetric(vertical: 14),
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: _addToQueue,
                    icon: const Icon(Icons.playlist_add, size: 18),
                    label: const Text('Fila'),
                    style: OutlinedButton.styleFrom(
                      padding: const EdgeInsets.symmetric(vertical: 14),
                    ),
                  ),
                ),
              ],
            ),
        ],
      ),
    );
  }

  Widget _buildQueueCard(ThemeData theme) {
    return SectionCard(
      title: 'Fila (${_queue.length})',
      trailing: _busy
          ? null
          : Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextButton(
                  onPressed: () => setState(_queue.clear),
                  child: const Text('Limpar'),
                ),
                TextButton(
                  onPressed: _runQueue,
                  child: const Text('Baixar fila'),
                ),
              ],
            ),
      child: Column(
        children: [
          for (final item in List<QueueItem>.from(_queue))
            ListTile(
              contentPadding: EdgeInsets.zero,
              dense: true,
              title: Text(
                item.title ?? item.url,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: theme.textTheme.bodyMedium,
              ),
              subtitle: item.error == null
                  ? Text(item.url, maxLines: 1, overflow: TextOverflow.ellipsis)
                  : Text(
                      item.error!,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(color: theme.colorScheme.error),
                    ),
              trailing: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  StatusChip(status: item.status),
                  IconButton(
                    tooltip: 'Remover',
                    onPressed: _busy
                        ? null
                        : () => setState(() => _queue.remove(item)),
                    icon: const Icon(Icons.delete_outline, size: 20),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}
