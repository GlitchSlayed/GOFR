// SPDX-License-Identifier: GPL-3.0-only
import 'dart:io';
import 'dart:ui' show AppExitType;

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:gofr_welcome/gofr/actions.dart';
import 'package:gofr_welcome/gofr/boot.dart';
import 'package:gofr_welcome/gofr/identity.dart';
import 'package:gofr_welcome/gofr/tour.dart';
import 'package:gofr_welcome/pages/welcome/welcome_page.dart';

Future<void> main(List<String> args) async {
  final once = args.contains('--once');
  final live = File('/usr/lib/gofr/live-system').existsSync();
  if (live && once) exit(0);
  final bootOnly = !live && (args.contains('--boot') ||
      (once && File(BootClient.pendingFile).existsSync()));
  final state = FirstLogin.forEnvironment(Platform.environment);
  // The GTK host already owns a window. Exit the whole process on the fast path.
  if (once && !bootOnly) {
    if (state == null) exit(0);
    try {
      if (await state.completed()) exit(0);
    } on FileSystemException {
      // Fall back to a readable tour; Finish can report a recoverable error.
    }
  }
  runApp(
    GofrWelcome(
      mode: args.contains('--whats-new')
          ? WelcomeMode.existingUser
          : WelcomeMode.firstBoot,
      actions: DesktopActions(),
      bootOnly: bootOnly,
      live: live,
      onFinish: () async {
        if (once && !bootOnly) await state!.finish();
        await ServicesBinding.instance.exitApplication(AppExitType.required);
      },
    ),
  );
}

class GofrWelcome extends StatelessWidget {
  const GofrWelcome({
    required this.onFinish,
    required this.actions,
    this.mode = WelcomeMode.firstBoot,
    this.bootOnly = false,
    this.live = false,
    super.key,
  });
  final WelcomeMode mode;
  final bool bootOnly;
  final bool live;
  final Future<void> Function() onFinish;
  final DesktopActions actions;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Welcome to GOFR',
      debugShowCheckedModeBanner: false,
      theme: gofrTheme(),
      highContrastTheme: gofrTheme(highContrast: true),
      home: bootOnly ? Scaffold(
        appBar: AppBar(title: const Text('Startup · GOFR')),
        body: SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 560),
                child: BootPicker(actions.boot),
              ),
            ),
          ),
        ),
      ) : Builder(
        builder: (context) => WelcomePage(
          mode: mode,
          onStart: () => Navigator.push<void>(
            context,
            MaterialPageRoute<void>(
              builder: (_) => Tour(actions: actions, onFinish: onFinish, live: live),
            ),
          ),
        ),
      ),
    );
  }
}
