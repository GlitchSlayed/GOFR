// SPDX-License-Identifier: GPL-3.0-only
import 'package:material_ui/material_ui.dart';
import 'package:gofr_welcome/gofr/actions.dart';
import 'package:gofr_welcome/gofr/boot.dart';
import 'package:gofr_welcome/gofr/identity.dart';
import 'package:gofr_welcome/pages/welcome/widgets/welcome_background.dart';

const _stops = [
  (
    icon: Icons.layers_outlined,
    title: 'Explore Strata',
    body: 'Press Super or select Activities to see your open windows. Start typing to find an app, or pick a window to switch to it.',
  ),
  (
    icon: Icons.keyboard_outlined,
    title: 'Make Strata yours',
    body: 'Set your own keyboard shortcuts, choose an accent color and adjust display scaling in Strata Settings. Select the clock for your calendar or the top right for Quick Settings.',
  ),
  (
    icon: Icons.power_settings_new,
    title: 'Choose how GOFR starts',
    body: 'RustyUKI manages both routes. You can skip this step. Changing your default takes a trial restart and a separate confirmation.',
  ),
  (
    icon: Icons.restore,
    title: 'Keep a way back',
    body: 'Keep a tested recovery image and an independent backup of your files. Separating home and system on Btrfs makes them easier to manage, but it isn’t a backup.',
  ),
  (
    icon: Icons.check_circle_outline,
    title: 'You’re ready',
    body: 'Press Super and search for Welcome to GOFR whenever you want to revisit this tour.',
  ),
];

class Tour extends StatefulWidget {
  const Tour({required this.onFinish, required this.actions, this.live = false, super.key});
  final Future<void> Function() onFinish;
  final DesktopActions actions;
  final bool live;

  @override
  State<Tour> createState() => _TourState();
}

class _TourState extends State<Tour> {
  int index = 0;
  bool busy = false;
  String? error;
  Map<String, bool>? checks;
  final _scroll = ScrollController();
  final _title = FocusNode(debugLabel: 'Tour heading', skipTraversal: true);

  void _focusStop() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      _title.requestFocus();
      if (_scroll.hasClients) _scroll.jumpTo(0);
    });
  }

  @override
  void initState() {
    super.initState();
    _focusStop();
  }

  @override
  void dispose() {
    _title.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void move(int offset) {
    if (busy) return;
    if (index + offset < 0) {
      Navigator.pop(context);
      return;
    }
    _focusStop();
    setState(() {
      index += offset;
      error = null;
    });
  }

  Future<void> perform(Future<void> Function() action, String failure) async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await action();
    } catch (_) {
      if (mounted) setState(() => error = failure);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final stop = widget.live && index == 2
        ? (
            icon: Icons.install_desktop,
            title: 'Try now, install when ready',
            body: 'This desktop is temporary. Your changes disappear at reboot. '
                'Open Install GOFR to review the virtual drive. Choose how GOFR '
                'starts from Welcome after you install and sign in.',
          )
        : _stops[index];
    final last = index == _stops.length - 1;
    final theme = Theme.of(context);
    return PopScope(
      canPop: !busy,
      child: WelcomeBackground(
        child: Scaffold(
          backgroundColor: Colors.transparent,
          body: SafeArea(
            child: Center(
              child: SingleChildScrollView(
                controller: _scroll,
                padding: const EdgeInsets.all(32),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 560),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        'GOFR  /  ${index + 1} OF ${_stops.length}',
                        style: theme.textTheme.labelMedium!.copyWith(
                          letterSpacing: 1.5,
                        ),
                      ),
                      const SizedBox(height: 14),
                      ExcludeSemantics(
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            for (int i = 0; i < _stops.length; i++)
                              AnimatedContainer(
                                duration: MediaQuery.disableAnimationsOf(context)
                                    ? Duration.zero
                                    : const Duration(milliseconds: 180),
                                margin: const EdgeInsets.symmetric(horizontal: 3),
                                width: i == index ? 30 : 12,
                                height: 4,
                                decoration: BoxDecoration(
                                  color: ice.withValues(
                                    alpha: i <= index ? 1 : 0.24,
                                  ),
                                  borderRadius: BorderRadius.circular(2),
                                ),
                              ),
                          ],
                        ),
                      ),
                      const SizedBox(height: 30),
                      Icon(stop.icon, size: 76, color: ice),
                      const SizedBox(height: 24),
                      Semantics(
                        header: true,
                        liveRegion: true,
                        child: Focus(
                          focusNode: _title,
                          child: Text(
                            stop.title,
                            style: theme.textTheme.headlineMedium,
                            textAlign: TextAlign.center,
                          ),
                        ),
                      ),
                      const SizedBox(height: 16),
                      Text(
                        stop.body,
                        style: theme.textTheme.bodyLarge!.copyWith(height: 1.5),
                        textAlign: TextAlign.center,
                      ),
                      if (index == 0) ...[
                        const SizedBox(height: 30),
                        const _KeyHint(),
                        const SizedBox(height: 20),
                        Wrap(
                          spacing: 12,
                          runSpacing: 10,
                          alignment: WrapAlignment.center,
                          children: [
                            OutlinedButton.icon(
                              onPressed: busy ? null : () => perform(
                                widget.actions.openFiles,
                                'Files could not open. Check that Nautilus is installed.',
                              ),
                              icon: const Icon(Icons.folder_outlined),
                              label: const Text('Open Files'),
                            ),
                            OutlinedButton.icon(
                              onPressed: busy ? null : () => perform(
                                widget.actions.openTerminal,
                                'Terminal could not open. Check that Ptyxis is installed.',
                              ),
                              icon: const Icon(Icons.terminal),
                              label: const Text('Open Terminal'),
                            ),
                          ],
                        ),
                      ],
                      if (index == 1) ...[
                        const SizedBox(height: 24),
                        OutlinedButton.icon(
                          onPressed: busy
                              ? null
                              : () => perform(
                                  widget.actions.openSettings,
                                  'Strata Settings could not start. You can continue the tour.',
                                ),
                          icon: const Icon(Icons.tune),
                          label: const Text('Open Strata Settings'),
                        ),
                      ],
                      if (index == 2) ...[
                        const SizedBox(height: 24),
                        if (widget.live)
                          OutlinedButton.icon(
                            onPressed: busy
                                ? null
                                : () => perform(
                                    widget.actions.openInstaller,
                                    'Could not open Install GOFR. Try again from Activities.',
                                  ),
                            icon: const Icon(Icons.install_desktop),
                            label: const Text('Open Install GOFR'),
                          )
                        else
                          BootPicker(
                            widget.actions.boot,
                            onChanging: (changing) {
                              if (mounted) setState(() => busy = changing);
                            },
                          ),
                      ],
                      if (index == 3) ...[
                        const SizedBox(height: 20),
                        OutlinedButton.icon(
                          onPressed: busy ? null : () => perform(() async {
                            setState(() => checks = null);
                            final result = await widget.actions.checkSession();
                            if (mounted) setState(() => checks = result);
                          }, 'Session checks are unavailable. Try gofr-check-session in Terminal.'),
                          icon: const Icon(Icons.check_circle_outline),
                          label: Text(busy ? 'Checking…' : 'Check this session'),
                        ),
                        const SizedBox(height: 10),
                        if (checks == null)
                          const Text('Local checks only. No settings change or report is uploaded.',
                              textAlign: TextAlign.center)
                        else
                          _SessionReport(checks!),
                      ],
                      if (error != null)
                        Semantics(
                          liveRegion: true,
                          child: Text(
                            error!,
                            textAlign: TextAlign.center,
                            style: TextStyle(color: theme.colorScheme.error),
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ),
          ),
          bottomNavigationBar: SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(20, 8, 20, 18),
              child: Wrap(
                alignment: WrapAlignment.spaceBetween,
                runSpacing: 8,
                spacing: 8,
                children: [
                  TextButton(
                    onPressed: busy ? null : () => move(-1),
                    child: const Text('Back'),
                  ),
                  FilledButton(
                    onPressed: busy
                        ? null
                        : () {
                            if (last) {
                              perform(
                                widget.onFinish,
                                'Couldn’t finish the tour. Retry or close the window to exit.',
                              );
                            } else {
                              move(1);
                            }
                          },
                    child: Text(
                      last ? (error == null ? 'Finish' : 'Retry') : 'Continue',
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _SessionReport extends StatelessWidget {
  const _SessionReport(this.checks);
  final Map<String, bool> checks;

  @override
  Widget build(BuildContext context) {
    final failed = checks.entries.where((e) => !e.value).map((e) => e.key).toList();
    return Semantics(
      liveRegion: true,
      child: Column(
        children: [
          Text('${checks.length - failed.length} of ${checks.length} session checks passed',
              textAlign: TextAlign.center),
          for (final name in failed)
            Text('Check: $name', textAlign: TextAlign.center),
          if (failed.isNotEmpty)
            const Text('Open Terminal and run gofr-check-session for the full list.',
                textAlign: TextAlign.center),
        ],
      ),
    );
  }
}

class _KeyHint extends StatelessWidget {
  const _KeyHint();

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return ExcludeSemantics(
      child: Wrap(
        spacing: 14,
        runSpacing: 8,
        alignment: WrapAlignment.center,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 10),
            decoration: BoxDecoration(
              color: ice.withValues(alpha: 0.08),
              border: Border.all(color: ice.withValues(alpha: 0.56)),
              borderRadius: BorderRadius.circular(10),
            ),
            child: Text(
              'Super',
              style: theme.textTheme.titleSmall!.copyWith(color: ice),
            ),
          ),
          const Icon(Icons.arrow_forward, size: 18),
          Text('Activities', style: theme.textTheme.titleSmall),
        ],
      ),
    );
  }
}
