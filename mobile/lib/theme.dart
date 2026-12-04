import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Aparência escolhida pelo usuário no menu de tema.
enum AppearanceMode { system, light, dark }

extension AppearanceModeLabel on AppearanceMode {
  String get label => switch (this) {
        AppearanceMode.system => 'Sistema',
        AppearanceMode.light => 'Claro',
        AppearanceMode.dark => 'Escuro',
      };

  IconData get icon => switch (this) {
        AppearanceMode.system => Icons.brightness_auto_outlined,
        AppearanceMode.light => Icons.light_mode_outlined,
        AppearanceMode.dark => Icons.dark_mode_outlined,
      };
}

/// Cor de destaque: o Material 3 deriva o esquema inteiro do seed.
class AccentOption {
  const AccentOption(this.label, this.value);

  final String label;
  final int value;

  Color get color => Color(value);
}

const accentOptions = <AccentOption>[
  AccentOption('Vermelho', 0xFFE03131),
  AccentOption('Laranja', 0xFFE8590C),
  AccentOption('Rosa', 0xFFC2255C),
  AccentOption('Roxo', 0xFF7048E8),
  AccentOption('Azul', 0xFF1971C2),
  AccentOption('Verde', 0xFF2F9E44),
];

/// Preferências visuais persistidas (tema e cor de destaque).
class ThemeController extends ChangeNotifier {
  ThemeController._(this._prefs, this._mode, this._accent);

  static const _modeKey = 'appearance_mode';
  static const _accentKey = 'accent_color';

  final SharedPreferences _prefs;
  AppearanceMode _mode;
  AccentOption _accent;

  static Future<ThemeController> load() async {
    final prefs = await SharedPreferences.getInstance();

    final savedMode = prefs.getString(_modeKey);
    final mode = AppearanceMode.values.firstWhere(
      (m) => m.name == savedMode,
      orElse: () => AppearanceMode.system,
    );

    final savedAccent = prefs.getInt(_accentKey);
    final accent = accentOptions.firstWhere(
      (a) => a.value == savedAccent,
      orElse: () => accentOptions.first,
    );

    return ThemeController._(prefs, mode, accent);
  }

  AppearanceMode get mode => _mode;
  AccentOption get accent => _accent;

  ThemeMode get themeMode => switch (_mode) {
        AppearanceMode.system => ThemeMode.system,
        AppearanceMode.light => ThemeMode.light,
        AppearanceMode.dark => ThemeMode.dark,
      };

  ThemeData themeFor(Brightness brightness) => ThemeData(
        colorSchemeSeed: _accent.color,
        useMaterial3: true,
        brightness: brightness,
      );

  Future<void> setMode(AppearanceMode value) async {
    if (value == _mode) return;
    _mode = value;
    notifyListeners();
    await _prefs.setString(_modeKey, value.name);
  }

  Future<void> setAccent(AccentOption value) async {
    if (value.value == _accent.value) return;
    _accent = value;
    notifyListeners();
    await _prefs.setInt(_accentKey, value.value);
  }
}
