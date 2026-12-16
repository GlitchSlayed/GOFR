// SPDX-License-Identifier: GPL-3.0-only
import 'dart:io';
import 'dart:ui' show AppExitType;

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:gofr_welcome/gofr/actions.dart';
import 'package:gofr_welcome/gofr/identity.dart';
import 'package:gofr_welcome/gofr/tour.dart';
import 'package:gofr_welcome/pages/welcome/welcome_page.dart';

Future<void> main(List<String> args) async {
  final once = args.contains('--once');
  final state = FirstLogin.forEnvironment(Platform.environment);
  // The GTK host already owns a window. Exit the whole process on the fast path.
  if (once) {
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
      onFinish: () async {
        if (once) await state!.finish();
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
    super.key,
  });
  final WelcomeMode mode;
  final Future<void> Function() onFinish;
  final DesktopActions actions;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Welcome to GOFR',
      debugShowCheckedModeBanner: false,
      theme: gofrTheme(),
      highContrastTheme: gofrTheme(highContrast: true),
      home: Builder(
        builder: (context) => WelcomePage(
          mode: mode,
          onStart: () => Navigator.push<void>(
            context,
            MaterialPageRoute<void>(
              builder: (_) => Tour(actions: actions, onFinish: onFinish),
            ),
          ),
        ),
      ),
    );
  }
}
