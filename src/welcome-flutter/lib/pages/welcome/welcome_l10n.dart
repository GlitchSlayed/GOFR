// SPDX-License-Identifier: GPL-3.0-only
import 'package:flutter/widgets.dart';

class WelcomeLocalizations {
  const WelcomeLocalizations();
  static WelcomeLocalizations of(BuildContext _) =>
      const WelcomeLocalizations();
  String welcomePageHeader(String product) => 'Welcome to $product';
}
