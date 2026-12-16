// SPDX-License-Identifier: GPL-3.0-only
// Adapted from Canonical ubuntu_init for GOFR on 2026-12-16. See UPSTREAM.md.
import 'package:gofr_welcome/pages/welcome/widgets/welcome_constants.dart';
import 'package:material_ui/material_ui.dart';
import 'package:gofr_welcome/gofr/copy.dart';
import 'package:gofr_welcome/gofr/identity.dart';

const _welcomeStatCardOpacity = 0.065;
const _icons = [
  Icons.layers_outlined,
  Icons.tune,
  Icons.power_settings_new,
  Icons.dns_outlined,
];

class WelcomeReleaseHighlights extends StatelessWidget {
  const WelcomeReleaseHighlights({required this.subtitle, super.key});

  final String subtitle;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          subtitle,
          textAlign: TextAlign.center,
          style: theme.textTheme.bodyMedium!.copyWith(
            color: theme.colorScheme.onSurfaceVariant,
          ),
        ),
        const SizedBox(height: kWizardSpacing),
        LayoutBuilder(
          builder: (context, bounds) {
            final width =
                bounds.maxWidth / MediaQuery.textScalerOf(context).scale(1);
            final columns = width > 710 ? 4 : (width > 340 ? 2 : 1);
            return Wrap(
              spacing: kWizardBarSpacing,
              runSpacing: kWizardBarSpacing,
              children: [
                for (final (index, stat) in highlights.indexed)
                  SizedBox(
                    width:
                        (bounds.maxWidth - (columns - 1) * kWizardBarSpacing) /
                        columns,
                    child: _WhatsNewStat(
                      icon: _icons[index],
                      value: stat.value,
                      description: stat.description,
                    ),
                  ),
              ],
            );
          },
        ),
      ],
    );
  }
}

class _WhatsNewStat extends StatelessWidget {
  const _WhatsNewStat({
    required this.value,
    required this.description,
    required this.icon,
  });
  final IconData icon;

  final String value;
  final String description;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 22),
      decoration: BoxDecoration(
        color: theme.colorScheme.onSurface.withValues(
          alpha: _welcomeStatCardOpacity,
        ),
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: ice.withValues(alpha: 0.15)),
      ),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(icon, color: ice, size: 32),
          const SizedBox(height: kWizardBarSpacing),
          Text(
            value,
            textAlign: TextAlign.center,
            style: theme.textTheme.titleLarge,
          ),
          const SizedBox(height: kWizardBarSpacing / 2),
          ConstrainedBox(
            constraints: BoxConstraints(
              minHeight:
                  MediaQuery.textScalerOf(context)
                      .scale(theme.textTheme.bodySmall!.fontSize!) *
                  (theme.textTheme.bodySmall!.height ?? 1.4) *
                  2,
            ),
            child: Text(
              description,
              textAlign: TextAlign.center,
              style: theme.textTheme.bodySmall!.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
