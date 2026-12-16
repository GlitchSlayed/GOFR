// SPDX-License-Identifier: GPL-3.0-only
// Adapted from Canonical ubuntu_init for GOFR on 2026-12-16. See UPSTREAM.md.
import 'package:gofr_welcome/gofr/identity.dart';

import 'dart:ui' as ui;

import 'package:material_ui/material_ui.dart';

/// The dark, full-window background used by the welcome page.
class WelcomeBackground extends StatelessWidget {
  const WelcomeBackground({required this.child, super.key});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    if (MediaQuery.highContrastOf(context) ||
        MediaQuery.disableAnimationsOf(context)) {
      return ColoredBox(color: colorScheme.surface, child: child);
    }

    return ColoredBox(
      color: ink,
      child: Stack(
        fit: StackFit.expand,
        children: [
          DecoratedBox(
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topCenter,
                end: Alignment.bottomCenter,
                colors: [
                  Colors.white.withValues(alpha: 0),
                  Colors.white.withValues(alpha: 0.05),
                ],
                stops: const [0.06, 1],
              ),
            ),
          ),
          Positioned(
            top: -6,
            left: 0,
            right: 0,
            height: 1000,
            child: OverflowBox(
              minWidth: 1720,
              maxWidth: 1720,
              child: ImageFiltered(
                imageFilter: ui.ImageFilter.blur(sigmaX: 130, sigmaY: 130),
                child: const CustomPaint(painter: _WelcomeGlowPainter()),
              ),
            ),
          ),
          child,
        ],
      ),
    );
  }
}

class _WelcomeGlowPainter extends CustomPainter {
  const _WelcomeGlowPainter();

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..shader = ui.Gradient.radial(
        Offset.zero,
        1,
        [
          ice.withValues(alpha: 0.34),
          ocean.withValues(alpha: 0.20),
          iris.withValues(alpha: 0.10),
          iris.withValues(alpha: 0),
        ],
        const [0, 0.32, 0.55, 0.75],
      );
    canvas
      ..save()
      ..translate(size.width * 0.5, size.height * 0.45)
      ..scale(size.width * 0.45, size.height * 0.40)
      ..drawCircle(Offset.zero, 1, paint)
      ..restore();
  }

  @override
  bool shouldRepaint(covariant _WelcomeGlowPainter oldDelegate) => false;
}
