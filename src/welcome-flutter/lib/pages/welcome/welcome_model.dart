// SPDX-License-Identifier: GPL-3.0-only
// GOFR, 2026-12-16: remove Canonical’s Ubuntu provisioning service dependency.
import 'package:gofr_welcome/gofr/identity.dart';

class WelcomeModel {
  bool introPlayed = false;
  String get productInfo => product;
  void markIntroPlayed() => introPlayed = true;
}
