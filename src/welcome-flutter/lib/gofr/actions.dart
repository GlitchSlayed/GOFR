// SPDX-License-Identifier: GPL-3.0-only
import 'dart:io';

/// This app never sets a login session, edits UEFI settings or starts a package transaction.
class DesktopActions {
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
