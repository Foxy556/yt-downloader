import 'dart:io';

import 'package:flutter/material.dart';
import 'package:open_filex/open_filex.dart';
import 'package:share_plus/share_plus.dart';

import '../storage.dart';
import '../utils.dart';
import '../widgets.dart';

class HistoryPage extends StatefulWidget {
  const HistoryPage({super.key, required this.store});

  final AppStore store;

  @override
  State<HistoryPage> createState() => _HistoryPageState();
}

class _HistoryPageState extends State<HistoryPage> {
  final TextEditingController _searchController = TextEditingController();
  String _query = '';

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  List<HistoryEntry> _filtered() {
    final query = _query.trim().toLowerCase();
    final items = widget.store.history;
    if (query.isEmpty) return items;
    return items
        .where((item) =>
            item.title.toLowerCase().contains(query) ||
            item.author.toLowerCase().contains(query) ||
            item.url.toLowerCase().contains(query))
        .toList();
  }

  Future<void> _open(HistoryEntry entry) async {
    if (!await File(entry.path).exists()) {
      _snack('O arquivo não está mais no dispositivo.');
      return;
    }
    final result = await OpenFilex.open(entry.path);
    if (result.type != ResultType.done && mounted) {
      _snack('Não foi possível abrir o arquivo.');
    }
  }

  Future<void> _share(HistoryEntry entry) async {
    if (!await File(entry.path).exists()) {
      _snack('O arquivo não está mais no dispositivo.');
      return;
    }
    await Share.shareXFiles([XFile(entry.path)], text: entry.title);
  }

  Future<void> _remove(HistoryEntry entry) async {
    await widget.store.removeHistory(entry);
    if (mounted) setState(() {});
  }

  Future<void> _clearAll() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Limpar histórico?'),
        content: const Text('Os arquivos baixados não serão apagados.'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancelar'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Limpar'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    await widget.store.clearHistory();
    if (mounted) setState(() {});
  }

  void _snack(String message) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(message)));
  }

  @override
  Widget build(BuildContext context) {
    final items = _filtered();
    final theme = Theme.of(context);

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
          child: Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _searchController,
                  onChanged: (value) => setState(() => _query = value),
                  decoration: InputDecoration(
                    hintText: 'Buscar por título, canal ou link',
                    prefixIcon: const Icon(Icons.search),
                    border: const OutlineInputBorder(),
                    isDense: true,
                    suffixIcon: _query.isEmpty
                        ? null
                        : IconButton(
                            tooltip: 'Limpar busca',
                            icon: const Icon(Icons.close, size: 18),
                            onPressed: () {
                              _searchController.clear();
                              setState(() => _query = '');
                            },
                          ),
                  ),
                ),
              ),
              const SizedBox(width: 8),
              IconButton.filledTonal(
                tooltip: 'Limpar histórico',
                onPressed: items.isEmpty ? null : _clearAll,
                icon: const Icon(Icons.delete_sweep_outlined),
              ),
            ],
          ),
        ),
        Expanded(
          child: items.isEmpty
              ? const EmptyState(
                  icon: Icons.history,
                  title: 'Nenhum download no histórico',
                  subtitle: 'Os vídeos baixados aparecem aqui.',
                )
              : ListView.separated(
                  padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
                  itemCount: items.length,
                  separatorBuilder: (_, _) => const SizedBox(height: 8),
                  itemBuilder: (context, index) {
                    final entry = items[index];
                    return Card(
                      elevation: 0,
                      clipBehavior: Clip.antiAlias,
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(12),
                        side: BorderSide(color: theme.colorScheme.outlineVariant),
                      ),
                      child: ListTile(
                        onTap: () => _open(entry),
                        leading: ClipRRect(
                          borderRadius: BorderRadius.circular(8),
                          child: entry.thumbnail.isEmpty
                              ? Container(
                                  width: 64,
                                  height: 40,
                                  color: theme.colorScheme.surfaceContainerHighest,
                                  child: const Icon(Icons.movie_outlined, size: 18),
                                )
                              : Image.network(
                                  entry.thumbnail,
                                  width: 64,
                                  height: 40,
                                  fit: BoxFit.cover,
                                  errorBuilder: (_, _, _) => Container(
                                    width: 64,
                                    height: 40,
                                    color: theme.colorScheme.surfaceContainerHighest,
                                    child: const Icon(Icons.movie_outlined, size: 18),
                                  ),
                                ),
                        ),
                        title: Text(
                          entry.title,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: theme.textTheme.bodyMedium
                              ?.copyWith(fontWeight: FontWeight.w600),
                        ),
                        subtitle: Text(
                          '${formatDate(entry.date)}  •  ${formatBytes(entry.bytes)}',
                          style: theme.textTheme.bodySmall,
                        ),
                        trailing: PopupMenuButton<String>(
                          tooltip: 'Ações',
                          onSelected: (value) {
                            switch (value) {
                              case 'open':
                                _open(entry);
                              case 'share':
                                _share(entry);
                              case 'remove':
                                _remove(entry);
                            }
                          },
                          itemBuilder: (context) => const [
                            PopupMenuItem(value: 'open', child: Text('Abrir')),
                            PopupMenuItem(value: 'share', child: Text('Compartilhar')),
                            PopupMenuItem(value: 'remove', child: Text('Remover')),
                          ],
                        ),
                      ),
                    );
                  },
                ),
        ),
      ],
    );
  }
}
