// SPDX-License-Identifier: GPL-3.0-only
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:gofr_welcome/gofr/boot.dart';

class FakeClient extends BootClient {
  BootState state = const BootState(Backend.manager);
  int mutations = 0;

  @override
  Future<BootState> read() async => state;

  @override
  Future<void> trial(Backend target) async {
    mutations++;
    state = BootState(state.current, pending: target, phase: 'armed');
  }

  @override
  Future<void> resolve({required bool keep}) async {
    mutations++;
    state = BootState(keep ? state.pending! : state.current);
  }
}

void main() {
  testWidgets('select and cancel never request elevation; trial precedes keep', (t) async {
    final client = FakeClient();
    await t.pumpWidget(MaterialApp(home: Scaffold(body: BootPicker(client))));
    await t.pumpAndSettle();
    Future<void> press(String text) async {
      await t.tap(find.text(text).last);
      await t.pumpAndSettle();
    }
    await press('Direct UKI');
    await press('Review one-time trial');
    await press('Cancel');
    expect(client.mutations, 0);
    await press('Review one-time trial');
    await press('Schedule trial');
    expect(client.mutations, 1);
    expect(find.text('Keep for future boots'), findsNothing);
    expect(client.state.current, Backend.manager);
    await press('Discard trial');
    await press('Discard trial');
    expect(client.state.pending, isNull);
  });

  testWidgets('rebooted trial requires a second explicit confirmation', (t) async {
    final client = FakeClient()
      ..state = const BootState(Backend.manager, pending: Backend.direct, phase: 'armed', rebooted: true);
    await t.pumpWidget(MaterialApp(home: Scaffold(body: BootPicker(client))));
    await t.pumpAndSettle();
    await t.tap(find.text('Keep for future boots'));
    await t.pumpAndSettle();
    expect(client.mutations, 0);
    await t.tap(find.text('Keep this route'));
    await t.pumpAndSettle();
    expect(client.state.current, Backend.direct);
    expect(client.mutations, 1);
  });
}
