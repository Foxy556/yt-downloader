import 'package:flutter/material.dart';

import '../theme.dart';

/// Abre o menu de tema (aparência + cor de destaque) como folha inferior.
Future<void> showThemeSheet(BuildContext context, ThemeController controller) {
  return showModalBottomSheet<void>(
    context: context,
    showDragHandle: true,
    builder: (_) => AnimatedBuilder(
      animation: controller,
      builder: (context, child) => _ThemeSheet(controller: controller),
    ),
  );
}

class _ThemeSheet extends StatelessWidget {
  const _ThemeSheet({required this.controller});

  final ThemeController controller;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(20, 4, 20, 24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text('Tema', style: theme.textTheme.titleLarge),
            const SizedBox(height: 4),
            Text(
              'Aparência e cor de destaque do app.',
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
              ),
            ),
            const SizedBox(height: 16),
            SizedBox(
              width: double.infinity,
              child: SegmentedButton<AppearanceMode>(
                segments: [
                  for (final mode in AppearanceMode.values)
                    ButtonSegment<AppearanceMode>(
                      value: mode,
                      label: Text(mode.label),
                      icon: Icon(mode.icon, size: 18),
                    ),
                ],
                selected: {controller.mode},
                showSelectedIcon: false,
                onSelectionChanged: (selection) =>
                    controller.setMode(selection.first),
              ),
            ),
            const SizedBox(height: 22),
            Text(
              'COR DE DESTAQUE',
              style: theme.textTheme.labelSmall?.copyWith(
                letterSpacing: 0.8,
                fontWeight: FontWeight.w700,
                color: theme.colorScheme.onSurfaceVariant,
              ),
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 12,
              runSpacing: 12,
              children: [
                for (final option in accentOptions)
                  _AccentSwatch(
                    option: option,
                    selected: option.value == controller.accent.value,
                    onTap: () => controller.setAccent(option),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _AccentSwatch extends StatelessWidget {
  const _AccentSwatch({
    required this.option,
    required this.selected,
    required this.onTap,
  });

  final AccentOption option;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Semantics(
      label: option.label,
      selected: selected,
      button: true,
      child: Tooltip(
        message: option.label,
        child: InkWell(
          onTap: onTap,
          customBorder: const CircleBorder(),
          child: Container(
            width: 48,
            height: 48,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: option.color,
              border: Border.all(
                color: selected ? theme.colorScheme.onSurface : Colors.transparent,
                width: 2.5,
              ),
            ),
            child: selected
                ? const Icon(Icons.check, color: Colors.white, size: 22)
                : null,
          ),
        ),
      ),
    );
  }
}
