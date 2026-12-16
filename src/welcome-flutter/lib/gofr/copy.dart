// SPDX-License-Identifier: GPL-3.0-only
const kWelcomeLeadIntro = 'Meet Strata, your Wayland desktop.';
const kWelcomeLeadPromise =
    'Find your apps, arrange windows and make it yours.';
const kWelcomePlanSemanticLabel = 'Tour stops';
const kWelcomePartDesktop = 'Strata';
const kWelcomePartShortcuts = 'Shortcuts';
const kWelcomePartBoot = 'Startup';
const kWelcomePartRecovery = 'Recovery';
const kWelcomePartReady = 'Ready';
const kWelcomeSeeWhatsNew = 'See what’s new';
const kWelcomeStart = 'Start tour';
const kWelcomeBackToWelcome = 'Back to welcome';
const kWhatsNewSubtitle = 'From launching an app to starting your computer.';
const kExistingSubtitle = 'Explore what’s changed in Strata and GOFR.';
String welcomeWhatsNewTitle(String product) => 'What’s new in $product';

const highlights = <({String value, String description})>[
  (value: 'Strata', description: 'Find apps and windows in Activities'),
  (value: 'Settings', description: 'Adjust display scale and shortcuts'),
  (value: 'RustyUKI', description: 'Start with a unified kernel image'),
  (value: 'Btrfs', description: 'Keep home and system files separate'),
];
