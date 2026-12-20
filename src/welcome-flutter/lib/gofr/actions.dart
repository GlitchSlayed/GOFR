// SPDX-License-Identifier: GPL-3.0-only
import 'dart:convert';
import 'dart:io';
import 'package:gofr_welcome/gofr/boot.dart';

/// This app never sets a login session, edits UEFI settings or starts a package transaction.
class DesktopActions {
  BootClient get boot => const BootClient();

  /// Local, read-only probes. Failure names are useful; no raw subprocess output
  /// or per-user configuration is rendered or sent to another service.
  Future<Map<String, bool>> checkSession() async {
    final result = await Process.run('/usr/bin/gofr-check-session', const []);
    if (result.exitCode != 0 && result.exitCode != 1) {
      throw StateError('Session checks unavailable');
    }
    final data = jsonDecode(result.stdout as String) as Map<String, dynamic>;
    if (data.isEmpty || data.values.any((v) => v is! bool)) {
      throw const FormatException('Invalid session checks');
    }
    final checks = Map<String, bool>.from(data);
    if (checks.values.every((v) => v) != (result.exitCode == 0)) {
      throw const FormatException('Inconsistent session checks');
    }
    return checks;
  }

  Future<void> openFiles() => _desktop('org.gnome.Nautilus');
  Future<void> openTerminal() => _desktop('org.gnome.Ptyxis');

  Future<void> _desktop(String id) async {
    final result = await Process.run('/usr/bin/gio', [
      'launch', '/usr/share/applications/$id.desktop',
    ]);
    if (result.exitCode != 0) throw StateError('Could not open $id');
  }

  Future<void> openInstaller() async {
    await Process.start(
      '/usr/bin/gofr-installer',
      const [],
      mode: ProcessStartMode.detached,
    );
  }

  // Open the installed settings app, not another compositor or a shell command.
  Future<void> openSettings() async {
    await Process.start(
      '/usr/bin/strata-settings',
      const [],
      mode: ProcessStartMode.detached,
    );
  }
}

/// Only the autostart entry reads or sets this per-user versioned marker.
/// Reopening Welcome from the app menu is always supported.
class FirstLogin {
  const FirstLogin(this.file);
  final File file;

  static FirstLogin? forEnvironment(Map<String, String> environment) {
    final state = environment['XDG_STATE_HOME'];
    final home = environment['HOME'];
    final root = state != null && state.startsWith('/')
        ? state
        : home != null && home.startsWith('/')
        ? '$home/.local/state'
        : null;
    return root == null
        ? null
        : FirstLogin(File('$root/gofr/welcome-45.complete'));
  }

  Future<bool> completed() async => file.exists();

  Future<void> finish() async {
    await file.parent.create(recursive: true);
    try {
      await file.create(exclusive: true);
    } on FileSystemException {
      if (!await file.exists()) rethrow;
    }
  }
}
