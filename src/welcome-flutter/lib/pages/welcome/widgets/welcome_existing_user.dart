// SPDX-License-Identifier: GPL-3.0-only
// Adapted from Canonical ubuntu_init for GOFR on 2026-12-16. See UPSTREAM.md.
import 'package:material_ui/material_ui.dart';
import 'package:gofr_welcome/pages/welcome/welcome_l10n.dart';
import 'package:gofr_welcome/pages/welcome/widgets/welcome_constants.dart';
import 'package:gofr_welcome/gofr/copy.dart';
import 'package:gofr_welcome/pages/welcome/widgets/welcome_release_highlights.dart';
import 'package:gofr_welcome/pages/welcome/widgets/welcome_title.dart';

class WelcomeExistingUser extends StatelessWidget {
  const WelcomeExistingUser({
    required this.product,
    required this.titleFocusNode,
    super.key,
  });

  final String product;
  final FocusNode titleFocusNode;

  @override
  Widget build(BuildContext context) {
    final l10n = WelcomeLocalizations.of(context);
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: kWelcomeContentMaxWidth),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          WelcomeTitle(
            text: l10n.welcomePageHeader(product),
            focusNode: titleFocusNode,
          ),
          const SizedBox(height: kWizardBarSpacing),
          const WelcomeReleaseHighlights(subtitle: kExistingSubtitle),
        ],
      ),
    );
  }
}
