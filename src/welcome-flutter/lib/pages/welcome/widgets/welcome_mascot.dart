// SPDX-License-Identifier: GPL-3.0-only
// Adapted from Canonical ubuntu_init for GOFR on 2026-12-16. See UPSTREAM.md.
import 'package:material_ui/material_ui.dart';
import 'package:gofr_welcome/gofr/identity.dart';

/// The mascot animation shown at the top of the welcome page.
class WelcomeMascot extends StatefulWidget {
  const WelcomeMascot({this.played = false, super.key});

  static const size = 220.0;
  static const compactSize = 120.0;

  final bool played;

  @override
  WelcomeMascotState createState() => WelcomeMascotState();
}

class WelcomeMascotState extends State<WelcomeMascot>
    with SingleTickerProviderStateMixin {
  late final _controller = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 600),
  );
  bool _finished = false;

  void finish() {
    _finished = true;
    _controller.stop();
    _controller.value = 1;
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (widget.played || _finished || MediaQuery.disableAnimationsOf(context)) {
      finish();
    } else if (!_controller.isAnimating && !_controller.isCompleted) {
      _controller.forward();
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return SizedBox.square(
      dimension: WelcomeMascot.size,
      child: AnimatedBuilder(
        animation: _controller,
        builder: (context, _) => CustomPaint(
          painter: StrataMark(Curves.easeOutCubic.transform(_controller.value)),
        ),
      ),
    );
  }
}
