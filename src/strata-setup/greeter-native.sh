#!/usr/bin/bash
# SPDX-License-Identifier: MIT
# ReGreet only. No shell session, PAM changes, fallback display or greeter
# command supplied by the user's environment.
set -euo pipefail
fail() { echo "GOFR native greeter: $*" >&2; exit 1; }
CAGE=/usr/libexec/gofr-regreet-cage
[[ $EUID != 0 && $(/usr/bin/id -un) == greetd ]] || fail 'expected the Fedora greeter account'
[[ ! -e /usr/lib/gofr/live-system ]] || fail 'installed system only'
[[ ${XDG_RUNTIME_DIR:-} == "/run/user/$EUID" && -d $XDG_RUNTIME_DIR &&
   -O $XDG_RUNTIME_DIR && ! -L $XDG_RUNTIME_DIR ]] || fail 'missing private PAM runtime directory'
[[ ${GREETD_SOCK:-} == /run/* && -S $GREETD_SOCK && ! -L $GREETD_SOCK ]] || fail 'greetd IPC unavailable'
[[ -x $CAGE && ! -L $CAGE && -x /usr/bin/regreet &&
   -x /usr/libexec/gofr-regreet-client ]] || fail 'missing dedicated greeter programs'

if [[ $# == 1 && $1 == --client ]]; then
    # Cage automatically allocates wayland-N. Require our exact private
    # launcher as parent and no active X connection or inherited socket fd.
    [[ /proc/$PPID/exe -ef $CAGE && -z ${DISPLAY:-} && -z ${WAYLAND_SOCKET:-}
       && ${WAYLAND_DISPLAY:-} =~ ^wayland-[0-9]+$
       && -S $XDG_RUNTIME_DIR/$WAYLAND_DISPLAY && -O $XDG_RUNTIME_DIR/$WAYLAND_DISPLAY
       && ! -L $XDG_RUNTIME_DIR/$WAYLAND_DISPLAY ]] || fail 'not a private Cage display'
    export GDK_BACKEND=wayland GSK_RENDERER=cairo GTK_USE_PORTAL=0 GDK_DEBUG=no-portals
    exec /usr/bin/regreet --config /etc/greetd/gofr-regreet.toml --log-level off
fi

[[ $# == 0 ]] || fail 'invalid arguments'
unset DISPLAY XAUTHORITY WAYLAND_DISPLAY WAYLAND_SOCKET GOFR_KIOSK_SOCKET GOFR_NATIVE_ID
unset WLR_DRM_DEVICES WLR_RENDER_DRM_DEVICE WLR_LIBINPUT_NO_DEVICES WLR_XWAYLAND
export LIBSEAT_BACKEND=logind WLR_BACKENDS=drm,libinput WLR_RENDERER=pixman
exec "$CAGE" -- /usr/libexec/gofr-regreet-client
