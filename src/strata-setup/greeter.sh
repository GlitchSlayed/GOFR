#!/usr/bin/bash
# SPDX-License-Identifier: MIT
# Pre-login graphics only. greetd opens/closes both PAM sessions and owns IPC.
set -euo pipefail
fail() { echo "GOFR greeter: $*" >&2; exit 1; }

# Do not start from a desktop, root, or the live installer account.
[[ $EUID != 0 && $(/usr/bin/id -un) == greetd ]] || fail 'expected the Fedora greeter account'
[[ ! -e /usr/lib/gofr/live-system ]] || fail 'installed system only'
[[ ${XDG_RUNTIME_DIR:-} == "/run/user/$EUID" && -d $XDG_RUNTIME_DIR &&
   -O $XDG_RUNTIME_DIR && ! -L $XDG_RUNTIME_DIR ]] || fail 'missing private PAM runtime directory'
[[ ${GREETD_SOCK:-} == /run/* && -S $GREETD_SOCK ]] || fail 'greetd IPC unavailable'

if [[ $# == 1 && $1 == --client ]]; then
    # Weston exported this socket through its watched autolaunch. Keep the
    # greeter UI/environment out of the authenticated desktop session.
    [[ ${WAYLAND_DISPLAY:-} =~ ^gofr-greeter-[0-9]+$ &&
        -S $XDG_RUNTIME_DIR/$WAYLAND_DISPLAY && -O $XDG_RUNTIME_DIR/$WAYLAND_DISPLAY ]] ||
        fail 'missing private greeter Wayland socket'
    export GDK_BACKEND=wayland GSK_RENDERER=cairo GTK_USE_PORTAL=0 GDK_DEBUG=no-portals
    exec /usr/bin/regreet --config /etc/greetd/gofr-regreet.toml --log-level off
fi

[[ $# == 0 ]] || fail 'invalid arguments'
[[ -x /usr/bin/regreet && -x /usr/libexec/gofr-regreet-client ]] || fail 'missing ReGreet installation'
unset DISPLAY XAUTHORITY WAYLAND_DISPLAY WAYLAND_SOCKET GOFR_KIOSK_SOCKET
export LIBSEAT_BACKEND=logind
exec /usr/bin/weston --backend=drm --renderer=pixman \
    --config=/etc/greetd/gofr-greeter.ini --socket="gofr-greeter-$$"
