// SPDX-License-Identifier: GPL-3.0-only
// Adapted from Canonical ubuntu_init for GOFR on 2026-12-16. See UPSTREAM.md.
import 'package:material_ui/material_ui.dart';

class WelcomeTitle extends StatelessWidget {
  const WelcomeTitle({required this.text, required this.focusNode, super.key});

  final String text;
  final FocusNode focusNode;

  @override
  Widget build(BuildContext context) {
    return Focus(
      focusNode: focusNode,
      skipTraversal: true,
      child: Semantics(
        header: true,
        child: Text(
          text,
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.headlineMedium,
        ),
      ),
    );
  }
}
