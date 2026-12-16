// SPDX-License-Identifier: GPL-3.0-only
// Adapted from Canonical ubuntu_init for GOFR on 2026-12-16. See UPSTREAM.md.
import 'package:material_ui/material_ui.dart';

class WelcomeLink extends StatelessWidget {
  const WelcomeLink({
    required this.label,
    required this.onPressed,
    this.focusNode,
    super.key,
  });

  final String label;
  final VoidCallback onPressed;
  final FocusNode? focusNode;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return TextButton(
      onPressed: onPressed,
      focusNode: focusNode,
      style: TextButton.styleFrom(
        foregroundColor: theme.colorScheme.onSurface,
        padding: EdgeInsets.zero,
        minimumSize: const Size(44, 44),
        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
        textStyle: theme.textTheme.bodyMedium!.copyWith(
          decoration: TextDecoration.underline,
        ),
      ),
      child: Text(label),
    );
  }
}
