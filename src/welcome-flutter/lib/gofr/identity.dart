// SPDX-License-Identifier: GPL-3.0-only
import 'package:material_ui/material_ui.dart';

const product = 'GOFR 45';
const ink = Color(0xff291c2a);
const ice = Color(0xffffa47c);
const ocean = Color(0xffe95420);
const iris = Color(0xff772953);

ThemeData gofrTheme({bool highContrast = false}) {
  final scheme = ColorScheme.fromSeed(
    seedColor: ice,
    brightness: Brightness.dark,
    contrastLevel: highContrast ? 1 : 0,
  );
  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: highContrast ? Colors.black : ink,
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(120, 46),
        backgroundColor: highContrast ? Colors.white : ice,
        foregroundColor: ink,
      ),
    ),
  );
}

class StrataMark extends CustomPainter {
  const StrataMark(this.reveal);
  final double reveal;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 220, size.height / 220);
    final plate = Path()
      ..moveTo(14, 73)
      ..lineTo(110, 25)
      ..lineTo(206, 73)
      ..lineTo(110, 121)
      ..close();
    for (final (layer, color) in [ice, ocean, iris].indexed.toList().reversed) {
      canvas.save();
      canvas.translate(0, 18 + layer * 30 * reveal);
      canvas.drawPath(
        plate.shift(const Offset(0, 7)),
        Paint()..color = Color.lerp(color, ink, .5)!,
      );
      canvas.drawPath(plate, Paint()..color = color);
      if (layer == 0) {
        final letter = Path()
          ..moveTo(147, 62)
          ..lineTo(113, 45)
          ..lineTo(58, 73)
          ..lineTo(110, 100)
          ..lineTo(162, 74)
          ..lineTo(116, 74)
          ..lineTo(98, 83);
        canvas.drawPath(
          letter,
          Paint()
            ..color = ink
            ..style = PaintingStyle.stroke
            ..strokeWidth = 9
            ..strokeJoin = StrokeJoin.round,
        );
      }
      canvas.restore();
    }
  }

  @override
  bool shouldRepaint(covariant StrataMark oldDelegate) =>
      reveal != oldDelegate.reveal;
}
