// SPDX-License-Identifier: GPL-3.0-only
// Adapted from Canonical ubuntu_init for GOFR on 2026-12-16. See UPSTREAM.md.
import 'package:material_ui/material_ui.dart';
import 'package:gofr_welcome/pages/welcome/welcome_l10n.dart';
import 'package:gofr_welcome/pages/welcome/widgets/welcome_constants.dart';
import 'package:gofr_welcome/pages/welcome/widgets/welcome_link.dart';
import 'package:gofr_welcome/gofr/copy.dart';
import 'package:gofr_welcome/pages/welcome/widgets/welcome_title.dart';

const _welcomeLeadMaxWidth = 640.0;
const _welcomePlanConnectorWidth = 28.0;
const _welcomePlanMaxWidth = 860.0;

/// The main welcome message and the parts that setup will cover.
class WelcomeHome extends StatelessWidget {
  const WelcomeHome({
    required this.product,
    required this.onSeeWhatsNew,
    required this.titleFocusNode,
    required this.seeWhatsNewFocusNode,
    super.key,
  });

  final String product;
  final VoidCallback onSeeWhatsNew;
  final FocusNode titleFocusNode;
  final FocusNode seeWhatsNewFocusNode;

  @override
  Widget build(BuildContext context) {
    final l10n = WelcomeLocalizations.of(context);
    final theme = Theme.of(context);
    final leadStyle = theme.textTheme.bodyLarge!.copyWith(
      color: theme.colorScheme.onSurfaceVariant,
    );
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: kWelcomeContentMaxWidth),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              WelcomeTitle(
                text: l10n.welcomePageHeader(product),
                focusNode: titleFocusNode,
              ),
              const SizedBox(height: kWizardSpacing / 2),
              ConstrainedBox(
                constraints: const BoxConstraints(
                  maxWidth: _welcomeLeadMaxWidth,
                ),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      kWelcomeLeadIntro,
                      textAlign: TextAlign.center,
                      style: leadStyle,
                    ),
                    Text(
                      kWelcomeLeadPromise,
                      textAlign: TextAlign.center,
                      style: leadStyle,
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: kWizardSpacing * 2),
        const WelcomePlan(),
        const SizedBox(height: kWizardSpacing * 2),
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: kWelcomeContentMaxWidth),
          child: WelcomeLink(
            label: kWelcomeSeeWhatsNew,
            onPressed: onSeeWhatsNew,
            focusNode: seeWhatsNewFocusNode,
          ),
        ),
      ],
    );
  }
}

/// The parts of setup, shown as an icon-and-title row.
class WelcomePlan extends StatelessWidget {
  const WelcomePlan({super.key});

  @override
  Widget build(BuildContext context) {
    return Semantics(
      container: true,
      explicitChildNodes: true,
      label: kWelcomePlanSemanticLabel,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: _welcomePlanMaxWidth),
        child: Wrap(
          alignment: WrapAlignment.center,
          runSpacing: 16,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            const _PlanEntry(
              icon: Icons.layers_outlined,
              label: kWelcomePartDesktop,
            ),
            const _PlanConnector(),
            const _PlanEntry(
              icon: Icons.keyboard_outlined,
              label: kWelcomePartShortcuts,
            ),
            const _PlanConnector(),
            const _PlanEntry(
              icon: Icons.power_settings_new,
              label: kWelcomePartBoot,
            ),
            const _PlanConnector(),
            const _PlanEntry(icon: Icons.restore, label: kWelcomePartRecovery),
            const _PlanConnector(),
            const _PlanEntry(
              icon: Icons.check_circle_outline,
              label: kWelcomePartReady,
            ),
          ],
        ),
      ),
    );
  }
}

class _PlanEntry extends StatelessWidget {
  const _PlanEntry({required this.icon, required this.label});

  final IconData icon;
  final String label;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 22, color: theme.colorScheme.onSurface),
        const SizedBox(width: kWizardSpacing / 2),
        Flexible(child: Text(label, style: theme.textTheme.titleSmall)),
      ],
    );
  }
}

class _PlanConnector extends StatelessWidget {
  const _PlanConnector();

  @override
  Widget build(BuildContext context) {
    return Container(
      width: _welcomePlanConnectorWidth,
      height: 1,
      margin: const EdgeInsets.symmetric(horizontal: kWizardSpacing / 2),
      color: Theme.of(context).colorScheme.outlineVariant.withAlpha(70),
    );
  }
}
