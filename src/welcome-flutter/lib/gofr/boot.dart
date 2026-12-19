// SPDX-License-Identifier: GPL-3.0-only
import 'dart:convert';
import 'dart:io';

import 'package:material_ui/material_ui.dart';

enum Backend {
  manager('systemd-boot', 'systemd-boot'),
  direct('direct', 'Direct UKI');

  const Backend(this.value, this.label);
  final String value;
  final String label;
  static Backend parse(Object? name) =>
      values.firstWhere((backend) => backend.value == name);
}

class BootState {
  const BootState(this.current, {this.pending, this.rebooted = false, this.phase, this.kernel});
  final Backend current;
  final Backend? pending;
  final bool rebooted;
  final String? phase;
  final String? kernel;
  bool get canKeep => phase == 'armed' && rebooted;
}

class BootFailure implements Exception {
  const BootFailure(this.code);
  final String code;

  String get message => switch (code) {
    'auth' => 'Authorization was cancelled or denied.',
    'live' => 'Choose how to boot after signing in to the installed system.',
    'secure-boot' =>
      'This preview cannot verify Secure Boot trust. Keep your current route.',
    'unmanaged' =>
      'The running kernel needs its own verified RustyUKI image and manifest.',
    'foreign-oneshot' =>
      'Another one-time startup is scheduled. Finish it before switching.',
    'wrong-boot' || 'restart-first' || 'unhealthy' =>
      'This boot did not pass the trial checks. Keep the previous default.',
    'unexpected-default' || 'foreign-entry' || 'duplicate-entry' =>
      'The firmware entries do not match the active GOFR route. Check them before switching.',
    'manager-missing' => 'A systemd-boot recovery entry is required.',
    'check-recovery' || 'firmware-changed' || 'trial-failed' || 'changed' =>
      'The change could not be verified. Check firmware startup entries and RustyUKI status before restarting.',
    _ => 'Boot choices are unavailable on this installation.',
  };
}

class BootClient {
  const BootClient();
  static const helper = '/usr/libexec/gofr-boot-choice';
  static const pendingFile = '/var/lib/gofr-boot-choice/pending.json';

  Future<Map<String, dynamic>> _run(List<String> args) async {
    final read = args.length == 1 && args.first == 'status';
    final result = await Process.run(
      read ? helper : '/usr/bin/pkexec',
      read ? args : ['--disable-internal-agent', helper, ...args],
      runInShell: false,
    );
    if (!read && (result.exitCode == 126 || result.exitCode == 127)) {
      throw const BootFailure('auth');
    }
    final data = jsonDecode(result.stdout as String) as Map<String, dynamic>;
    if (result.exitCode != 0 || data['error'] != null) {
      throw BootFailure(data['error'] as String? ?? 'not-ready');
    }
    return data;
  }

  Future<BootState> read() async {
    final data = await _run(['status']);
    return BootState(
      Backend.parse(data['backend']),
      pending: data['pending'] == null ? null : Backend.parse(data['pending']),
      rebooted: data['rebooted'] == true,
      phase: data['phase'] as String?,
      kernel: data['kernel'] as String?,
    );
  }

  Future<void> trial(Backend target) async {
    await _run(['trial', target.value]);
  }

  Future<void> resolve({required bool keep}) async {
    await _run([keep ? 'confirm' : 'discard']);
  }
}

/// Merely opening or skipping this stop never prompts for elevation.
class BootPicker extends StatefulWidget {
  const BootPicker(this.client, {super.key});
  final BootClient client;
  @override
  State<BootPicker> createState() => _BootPickerState();
}

class _BootPickerState extends State<BootPicker> {
  BootState? status;
  Backend? choice;
  String? notice;
  bool busy = false;

  @override
  void initState() {
    super.initState();
    refresh();
  }

  Future<void> refresh([String? message]) async {
    if (!mounted) return;
    setState(() => busy = true);
    try {
      final value = await widget.client.read();
      if (!mounted) return;
      setState(() {
        status = value;
        choice = value.current;
        notice = message;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        status = null;
        notice = message ?? (e is BootFailure ? e.message : const BootFailure('not-ready').message);
      });
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> ask({bool keep = false}) async {
    final previous = status;
    final selected = choice;
    if (busy || previous == null || selected == null) return;
    final trial = previous.pending == null;
    if (trial && previous.current == selected) return;
    if (keep && !previous.canKeep) return;
    final target = previous.pending ?? selected;
    final version = previous.kernel;
    final action = trial ? 'Schedule trial' : keep ? 'Keep this route' : 'Discard trial';
    setState(() => busy = true);
    final agreed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('$action?'),
        scrollable: true,
        content: Text(trial
            ? 'Try ${target.label} for one restart. This may register a firmware entry and schedule BootNext. Your normal default stays in place until you sign in and confirm. Keep a recovery USB nearby.'
            : version != null
                ? keep
                    ? 'Prefer kernel $version through ${target.label} for future boots? The previous image will be kept.'
                    : 'Keep the previous kernel as default. The trial image stays available for recovery.'
            : keep
                ? 'Make ${target.label} first in firmware BootOrder and save it for future RustyUKI updates. Other boot entries will be retained.'
                : 'Keep ${previous.current.label} as the default. This cancels the pending trial, not the current session.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: Text(action)),
        ],
      ),
    );
    if (!mounted) return;
    if (agreed != true) {
      setState(() => busy = false);
      return;
    }
    try {
      if (trial) {
        await widget.client.trial(target);
      } else {
        await widget.client.resolve(keep: keep);
      }
      await refresh(trial ? 'Restart when ready. Welcome will reopen.' : keep
          ? '${target.label} is now the default.' : 'Trial discarded.');
    } catch (e) {
      await refresh(e is BootFailure ? e.message : const BootFailure('check-recovery').message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = status;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (busy) const Text('Checking startup settings…', textAlign: TextAlign.center),
        if (state != null) ...[
          Text('Configured: ${state.current.label}', textAlign: TextAlign.center),
          if (state.pending == null) ...[
            for (final b in Backend.values)
              Padding(
                padding: const EdgeInsets.only(top: 10),
                child: Semantics(
                  selected: choice == b,
                  child: OutlinedButton(
                    onPressed: busy ? null : () => setState(() => choice = b),
                    child: Padding(
                      padding: const EdgeInsets.symmetric(vertical: 12),
                      child: Column(
                        children: [
                          Text(choice == b ? '✓ ${b.label}' : b.label),
                          Text(b == Backend.manager
                              ? 'Recommended for dual boot. Hold Space to open the picker.'
                              : 'Firmware loads the kernel directly. Use firmware for other systems.',
                              textAlign: TextAlign.center),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            const SizedBox(height: 12),
            FilledButton(
              onPressed: busy || choice == state.current ? null : () => ask(),
              child: const Text('Review one-time trial'),
            ),
          ] else ...[
            Text('Trial: ${state.pending!.label}', textAlign: TextAlign.center),
            if (state.kernel != null)
              Text('Kernel: ${state.kernel}', textAlign: TextAlign.center),
            Text(state.phase != 'armed'
                ? 'Setup was interrupted. Check the boot entries before restarting.'
                : state.rebooted
                    ? 'Keep this route only if the desktop and your devices work normally.'
                    : 'Restart to test it. You can still cancel.',
                textAlign: TextAlign.center),
            if (state.canKeep)
              FilledButton(
                onPressed: busy ? null : () => ask(keep: true),
                child: const Text('Keep for future boots'),
              ),
            if (state.phase != 'promoting')
              TextButton(
                onPressed: busy ? null : () => ask(),
                child: const Text('Discard trial'),
              ),
          ],
        ],
        if (notice != null)
          Semantics(liveRegion: true, child: Text(notice!, textAlign: TextAlign.center)),
        if (!busy && state == null)
          TextButton(onPressed: () => refresh(), child: const Text('Check again')),
      ],
    );
  }
}
