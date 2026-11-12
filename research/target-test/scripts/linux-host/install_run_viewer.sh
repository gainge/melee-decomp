#!/usr/bin/env sh
# Install (or refresh) the run viewer's systemd user unit and start it.
# Re-run after editing btt-run-viewer.service; the unit runs from the
# checkout, so code changes need only `systemctl --user restart btt-run-viewer`.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$UNIT_DIR"
cp "$HERE/btt-run-viewer.service" "$UNIT_DIR/btt-run-viewer.service"
cp "$HERE/btt-lua-export.service" "$UNIT_DIR/btt-lua-export.service"
systemctl --user daemon-reload
systemctl --user enable --now btt-lua-export.service
systemctl --user enable --now btt-run-viewer.service
if [ "$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null)" != "yes" ]; then
    echo "lingering is off: run 'loginctl enable-linger $(id -un)' so the viewer starts at boot" >&2
fi
systemctl --user --no-pager status btt-run-viewer.service | head -5
