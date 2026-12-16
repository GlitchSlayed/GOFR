// SPDX-License-Identifier: GPL-3.0-only
// Set GOFR_CAPTURE_DIR to an empty test directory to save real widget renders.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:material_ui/material_ui.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:gofr_welcome/gofr/actions.dart';
import 'package:gofr_welcome/main.dart';

class PreviewOnly extends DesktopActions {
  @override
  Future<void> openSettings() =>
      throw UnsupportedError('No host commands in tests');
}

void main() {
  testWidgets('first-run panes render at the GTK window size', (tester) async {
    final destination = Platform.environment['GOFR_CAPTURE_DIR'];
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(960, 680);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final key = GlobalKey();
    await tester.pumpWidget(
      RepaintBoundary(
        key: key,
        child: GofrWelcome(onFinish: () async {}, actions: PreviewOnly()),
      ),
    );

    Future<void> capture(String name) async {
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      if (destination == null || destination.isEmpty) return;
      final boundary =
          key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
      await tester.runAsync(() async {
        final image = await boundary.toImage(pixelRatio: 1.5);
        final data = await image.toByteData(format: ui.ImageByteFormat.png);
        final target = File('$destination/$name.png');
        await target.create(exclusive: true);
        await target.writeAsBytes(data!.buffer.asUint8List(), flush: true);
        image.dispose();
      });
    }

    await capture('GOFR-Welcome');
    await tester.tap(find.text('See what’s new'));
    await capture('GOFR-Whats-New');
    await tester.tap(find.text('Start tour'));
    await capture('GOFR-Strata-Tour');
    await tester.tap(find.text('Continue'));
    await capture('GOFR-Strata-Settings');
  });
}
