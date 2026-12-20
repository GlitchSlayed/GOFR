// SPDX-License-Identifier: GPL-3.0-only
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:gofr_welcome/gofr/boot.dart';

class FakeClient extends BootClient {
  BootState state = const BootState(Backend.manager, active: Backend.manager, allowed: true, revision: 'initial');
  int mutations = 0;

  @override
  Future<BootState> read() async => state;

  @override
  Future<void> trial(Backend target, String revision) async {
    expect(revision, state.revision);
    mutations++;
    state = BootState(state.current, pending: target, phase: 'armed', revision: 'pending');
  }

  @override
  Future<void> resolve({required bool keep, required String revision}) async {
    expect(revision, state.revision);
    mutations++;
    state = BootState(keep ? state.pending! : state.current);
  }
}

void main() {
  test('a mismatched RustyUKI build suggests keeping the boot route', () {
    expect(const BootFailure('unsupported-cli').message, contains('Keep your current boot route'));
  });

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
      ..state = const BootState(Backend.manager, pending: Backend.direct, phase: 'armed',
          active: Backend.direct, rebooted: true, ready: true, revision: 'trial');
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

  test('stale, incomplete or inconsistent status cannot offer promotion', () {
    final map = <String, dynamic>{
      'backend': 'systemd-boot', 'pending': 'direct', 'phase': 'armed',
      'active': 'direct', 'ready': true, 'rebooted': true,
      'running_kernel': '6.18', 'kernel': '6.18', 'revision': 'a' * 64,
    };
    expect(BootState.fromStatus(map).canKeep, isTrue);
    for (final override in [
      {'active': null}, {'active': 'systemd-boot'}, {'phase': 'promoting'},
      {'rebooted': false}, {'ready': false}, {'reason': 'unhealthy'}, {'kernel': '6.19'},
    ]) {
      expect(BootState.fromStatus({...map, ...override}).canKeep, isFalse);
    }
    expect(() => BootState.fromStatus({...map, 'revision': 'old'}), throwsA(isA<BootFailure>()));
  });

  testWidgets('fallback and refresh never authorize changes', (t) async {
    final client = FakeClient()
      ..state = const BootState(Backend.manager, active: Backend.manager, pending: Backend.direct,
          rebooted: true, phase: 'armed', reason: 'wrong-boot');
    await t.pumpWidget(MaterialApp(home: Scaffold(body: BootPicker(client))));
    await t.pumpAndSettle();
    expect(find.textContaining('fallen back'), findsOneWidget);
    expect(find.text('Keep for future boots'), findsNothing);
    await t.tap(find.text('Refresh startup status'));
    await t.pumpAndSettle();
    expect(client.mutations, 0);
  });
}
