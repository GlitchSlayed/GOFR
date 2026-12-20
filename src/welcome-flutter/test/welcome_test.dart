// SPDX-License-Identifier: GPL-3.0-only
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/services.dart';
import 'package:gofr_welcome/gofr/actions.dart';
import 'package:gofr_welcome/gofr/boot.dart';
import 'package:gofr_welcome/main.dart';
import 'package:gofr_welcome/pages/welcome/welcome_page.dart';

class _ReadOnlyBoot extends BootClient {
  @override
  Future<BootState> read() async => const BootState(Backend.manager);
}

class NoHost extends DesktopActions {
  @override
  BootClient get boot => _ReadOnlyBoot();

  int sessionChecks = 0;
  @override
  Future<Map<String, bool>> checkSession() async {
    sessionChecks++;
    return {'Wayland session': true, 'User bus': false};
  }

  int attempts = 0;
  final apps = <String>[];
  @override
  Future<void> openFiles() async {
    apps.add('Nautilus');
  }

  @override
  Future<void> openTerminal() async {
    apps.add('Ptyxis');
  }

  int installerOpens = 0;
  @override
  Future<void> openInstaller() async {
    installerOpens++;
  }

  @override
  Future<void> openSettings() async {
    attempts++;
  }
}

class PreviewHost extends NoHost {
  @override
  Future<void> openSettings() async {
    attempts++;
    throw StateError('Test host vanished');
  }
}

void main() {
  testWidgets('session checks are opt-in and show failed probes', (t) async {
    final host = NoHost();
    await t.pumpWidget(GofrWelcome(actions: host, onFinish: () async {}));
    await t.pumpAndSettle();
    for (final text in ['Start tour', 'Continue', 'Continue', 'Continue']) {
      await t.tap(find.text(text));
      await t.pumpAndSettle();
    }
    expect(host.sessionChecks, 0);
    await t.ensureVisible(find.text('Check this session'));
    await t.tap(find.text('Check this session'));
    await t.pumpAndSettle();
    expect(host.sessionChecks, 1);
    expect(find.text('1 of 2 session checks passed'), findsOneWidget);
    expect(find.text('Check: User bus'), findsOneWidget);
  });

  testWidgets('native apps open on demand only', (t) async {
    final host = NoHost();
    await t.pumpWidget(GofrWelcome(actions: host, onFinish: () async {}));
    await t.pumpAndSettle();
    await t.tap(find.text('Start tour'));
    await t.pumpAndSettle();
    expect(host.apps, isEmpty);
    for (final action in ['Open Files', 'Open Terminal']) {
      await t.ensureVisible(find.text(action));
      await t.tap(find.text(action));
      await t.pumpAndSettle();
    }
    expect(host.apps, ['Nautilus', 'Ptyxis']);
  });

  testWidgets('live tour offers the installer, never a firmware change', (t) async {
    final host = NoHost();
    await t.pumpWidget(GofrWelcome(actions: host, live: true, onFinish: () async {}));
    await t.pumpAndSettle();
    for (final text in ['Start tour', 'Continue', 'Continue']) {
      await t.tap(find.text(text));
      await t.pumpAndSettle();
    }
    expect(find.byType(BootPicker), findsNothing);
    expect(host.installerOpens, 0);
    await t.ensureVisible(find.text('Open Install GOFR'));
    await t.tap(find.text('Open Install GOFR'));
    await t.pumpAndSettle();
    expect(host.installerOpens, 1);
  });

  testWidgets('keyboard focus follows the tour and completion can be retried', (
    tester,
  ) async {
    var saves = 0;
    await tester.pumpWidget(
      GofrWelcome(
        actions: NoHost(),
        onFinish: () async {
          if (++saves == 1) throw const FileSystemException('read only');
        },
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Start tour'));
    await tester.pumpAndSettle();
    for (var i = 0; i < 4; i++) {
      expect(FocusManager.instance.primaryFocus?.debugLabel, 'Tour heading');
      await tester.tap(find.text('Continue'));
      await tester.pumpAndSettle();
    }
    await tester.tap(find.text('Finish'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Couldn’t finish'), findsOneWidget);
    await tester.tap(find.text('Retry'));
    await tester.pumpAndSettle();
    expect(saves, 2);
    expect(find.textContaining('Couldn’t finish'), findsNothing);
  });

  testWidgets('Tab and Enter from the first heading expose the highlights', (
    tester,
  ) async {
    await tester.pumpWidget(
      GofrWelcome(actions: NoHost(), onFinish: () async {}),
    );
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(find.text('Back to welcome').hitTestable(), findsOneWidget);
  });

  testWidgets(
    'settings open on request only and a missing settings app is recoverable',
    (tester) async {
      final actions = PreviewHost();
      await tester.pumpWidget(
        GofrWelcome(actions: actions, onFinish: () async {}),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Start tour'));
      await tester.pumpAndSettle();
      expect(actions.attempts, 0);
      expect(find.text('Super'), findsOneWidget);
      await tester.tap(find.text('Continue'));
      await tester.pumpAndSettle();
      expect(actions.attempts, 0);
      await tester.tap(find.text('Open Strata Settings'));
      await tester.pumpAndSettle();
      expect(actions.attempts, 1);
      expect(find.textContaining('could not start'), findsOneWidget);
      await tester.tap(find.text('Continue'));
      await tester.pumpAndSettle();
      expect(find.textContaining('could not start'), findsNothing);
      await tester.tap(find.text('Back'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Back'));
      await tester.pumpAndSettle();
      expect(find.text('Explore Strata'), findsOneWidget);
      await tester.tap(find.text('Back'));
      await tester.pumpAndSettle();
      expect(find.text('Welcome to GOFR 45'), findsOneWidget);
    },
  );

  testWidgets('large text and reduced motion on a narrow display', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(360, 550);
    tester.view.devicePixelRatio = 1;
    final dispatcher = tester.binding.platformDispatcher;
    dispatcher.textScaleFactorTestValue = 2;
    dispatcher.accessibilityFeaturesTestValue = const FakeAccessibilityFeatures(
      disableAnimations: true,
      highContrast: true,
    );
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(dispatcher.clearTextScaleFactorTestValue);
    addTearDown(dispatcher.clearAccessibilityFeaturesTestValue);
    await tester.pumpWidget(
      GofrWelcome(actions: NoHost(), onFinish: () async {}),
    );
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    await tester.tap(find.text('Start tour'));
    await tester.pumpAndSettle();
    expect(find.text('Explore Strata'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  test('per-user state honours absolute XDG paths and is repeatable', () async {
    final root = await Directory.systemTemp.createTemp('gofr-welcome-');
    addTearDown(() => root.delete(recursive: true));
    final marker = FirstLogin.forEnvironment({'XDG_STATE_HOME': root.path})!;
    expect(await marker.completed(), false);
    await marker.finish();
    await marker.finish();
    expect(await marker.completed(), true);
    expect(FirstLogin.forEnvironment({'HOME': 'relative'}), isNull);
    expect(
      FirstLogin.forEnvironment({
        'HOME': root.path,
        'XDG_STATE_HOME': 'unsafe',
      })!.file.path,
      '${root.path}/.local/state/gofr/welcome-45.complete',
    );
  });

  testWidgets(
    'new user can review first-login panes and finish without external actions',
    (tester) async {
      final actions = NoHost();
      var completed = 0;
      await tester.pumpWidget(
        GofrWelcome(
          actions: actions,
          onFinish: () async {
            completed++;
          },
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Welcome to GOFR 45'), findsOneWidget);
      for (final label in ['See what’s new', 'Back to welcome', 'Start tour']) {
        await tester.ensureVisible(find.text(label));
        await tester.tap(find.text(label));
        await tester.pumpAndSettle();
      }
      expect(find.text('Explore Strata'), findsOneWidget);
      expect(find.text('Activities'), findsOneWidget);
      for (var i = 0; i < 4; i++) {
        await tester.tap(find.text('Continue'));
        await tester.pumpAndSettle();
      }
      expect(completed, 0);
      await tester.tap(find.text('Finish'));
      await tester.pumpAndSettle();
      expect(completed, 1);
      expect(actions.attempts, 0);
    },
  );

  testWidgets('returning users and narrow displays', (tester) async {
    await tester.binding.setSurfaceSize(const Size(400, 570));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(
      GofrWelcome(
        actions: NoHost(),
        mode: WelcomeMode.existingUser,
        onFinish: () async {},
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('See what’s new'), findsNothing);
    expect(find.text('RustyUKI'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
