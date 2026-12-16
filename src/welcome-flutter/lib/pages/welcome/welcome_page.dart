// SPDX-License-Identifier: GPL-3.0-only
// Adapted from Canonical ubuntu_init for GOFR on 2026-12-16. See UPSTREAM.md.
import 'package:material_ui/material_ui.dart';
import 'package:gofr_welcome/pages/welcome/welcome_model.dart';
import 'package:gofr_welcome/pages/welcome/welcome_widgets.dart';

const _welcomeTransitionDuration = Duration(milliseconds: 300);
const _welcomeTransitionCurve = Curves.ease;
const _welcomePaneHiddenOffset = 0.04;
const _welcomeRevealDelay = Duration(milliseconds: 200);
const _welcomeContentRevealDuration = Duration(milliseconds: 500);
const _welcomeContentRevealCurve = Curves.ease;
const _welcomeHorizontalPadding = 40.0;

enum WelcomeMode { firstBoot, existingUser }

class WelcomePage extends StatefulWidget {
  const WelcomePage({
    required this.onStart,
    this.mode = WelcomeMode.firstBoot,
    super.key,
  });

  final WelcomeMode mode;
  final VoidCallback onStart;

  @override
  State<WelcomePage> createState() => _WelcomePageState();
}

class _WelcomePageState extends State<WelcomePage> {
  final welcomeState = WelcomeModel();
  final _mascotKey = GlobalKey<WelcomeMascotState>();
  final _homeTitleFocusNode = FocusNode();
  final _whatsNewTitleFocusNode = FocusNode();
  final _seeWhatsNewFocusNode = FocusNode();
  bool _showWhatsNew = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _homeTitleFocusNode.requestFocus();
    });
  }

  @override
  void dispose() {
    _homeTitleFocusNode.dispose();
    _whatsNewTitleFocusNode.dispose();
    _seeWhatsNewFocusNode.dispose();
    super.dispose();
  }

  void _finishIntro() {
    welcomeState.markIntroPlayed();
    _mascotKey.currentState?.finish();
    widget.onStart();
  }

  void _showWhatsNewPane() {
    setState(() => _showWhatsNew = true);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _whatsNewTitleFocusNode.requestFocus();
    });
  }

  void _showWelcome() {
    setState(() => _showWhatsNew = false);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _seeWhatsNewFocusNode.requestFocus();
    });
  }

  @override
  Widget build(BuildContext context) {
    final product = welcomeState.productInfo;
    final reduceMotion = MediaQuery.disableAnimationsOf(context);
    final transitionDuration = reduceMotion
        ? Duration.zero
        : _welcomeTransitionDuration;
    final isExistingUser = widget.mode == WelcomeMode.existingUser;

    return WelcomeBackground(
      child: Scaffold(
        backgroundColor: Colors.transparent,
        body: SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.only(
              top: kWizardSpacing * 2,
              bottom: kWizardSpacing,
              left: _welcomeHorizontalPadding,
              right: _welcomeHorizontalPadding,
            ),
            child: SizedBox(
              width: double.infinity,
              child: Column(
                children: [
                  AnimatedContainer(
                    duration: transitionDuration,
                    curve: _welcomeTransitionCurve,
                    width: double.infinity,
                    height: _showWhatsNew || isExistingUser
                        ? WelcomeMascot.compactSize
                        : WelcomeMascot.size,
                    child: FittedBox(
                      child: WelcomeMascot(
                        key: _mascotKey,
                        played: welcomeState.introPlayed,
                      ),
                    ),
                  ),
                  const SizedBox(height: kWizardSpacing / 2),
                  _WelcomeContentReveal(
                    child: isExistingUser
                        ? WelcomeExistingUser(
                            product: product,
                            titleFocusNode: _homeTitleFocusNode,
                          )
                        : Stack(
                            alignment: Alignment.topCenter,
                            children: [
                              _WelcomePane(
                                visible: !_showWhatsNew,
                                hiddenOffset: const Offset(
                                  0,
                                  -_welcomePaneHiddenOffset,
                                ),
                                duration: transitionDuration,
                                child: WelcomeHome(
                                  product: product,
                                  onSeeWhatsNew: _showWhatsNewPane,
                                  titleFocusNode: _homeTitleFocusNode,
                                  seeWhatsNewFocusNode: _seeWhatsNewFocusNode,
                                ),
                              ),
                              _WelcomePane(
                                visible: _showWhatsNew,
                                hiddenOffset: const Offset(
                                  0,
                                  _welcomePaneHiddenOffset,
                                ),
                                duration: transitionDuration,
                                child: WelcomeWhatsNew(
                                  product: product,
                                  onBack: _showWelcome,
                                  titleFocusNode: _whatsNewTitleFocusNode,
                                ),
                              ),
                            ],
                          ),
                  ),
                ],
              ),
            ),
          ),
        ),
        bottomNavigationBar: SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(20, 8, 20, 18),
            child: Wrap(
              alignment: WrapAlignment.end,
              children: [
                FilledButton(
                  onPressed: _finishIntro,
                  child: const Text(kWelcomeStart),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _WelcomeContentReveal extends StatelessWidget {
  const _WelcomeContentReveal({required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (MediaQuery.disableAnimationsOf(context)) return child;

    final delay = _welcomeRevealDelay;
    final total = delay + _welcomeContentRevealDuration;

    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: 1),
      duration: total,
      builder: (context, value, child) {
        final delayFraction = delay.inMilliseconds / total.inMilliseconds;
        final progress = ((value - delayFraction) / (1 - delayFraction)).clamp(
          0.0,
          1.0,
        );
        return Opacity(
          opacity: _welcomeContentRevealCurve.transform(progress),
          child: child,
        );
      },
      child: child,
    );
  }
}

class _WelcomePane extends StatelessWidget {
  const _WelcomePane({
    required this.visible,
    required this.hiddenOffset,
    required this.duration,
    required this.child,
  });

  final bool visible;
  final Offset hiddenOffset;
  final Duration duration;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return IgnorePointer(
      ignoring: !visible,
      child: ExcludeFocus(
        excluding: !visible,
        child: ExcludeSemantics(
          excluding: !visible,
          child: AnimatedOpacity(
            opacity: visible ? 1 : 0,
            duration: duration,
            curve: _welcomeTransitionCurve,
            child: AnimatedSlide(
              offset: visible ? Offset.zero : hiddenOffset,
              duration: duration,
              curve: _welcomeTransitionCurve,
              child: child,
            ),
          ),
        ),
      ),
    );
  }
}
