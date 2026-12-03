#!/usr/bin/env sh
# Runtime services use this checkout so viewer and scheduler updates take
# effect when their respective units restart.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$UNIT_DIR"
cp "$HERE/btt-run-viewer.service" "$UNIT_DIR/btt-run-viewer.service"
cp "$HERE/btt-lua-export.service" "$UNIT_DIR/btt-lua-export.service"
cp "$HERE/btt-search.service" "$UNIT_DIR/btt-search.service"
systemctl --user daemon-reload
systemctl --user enable --now btt-lua-export.service
systemctl --user enable --now btt-search.service
systemctl --user enable --now btt-run-viewer.service
if [ "$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null)" != "yes" ]; then
    echo "lingering is off: run 'loginctl enable-linger $(id -un)' so the viewer starts at boot" >&2
fi
systemctl --user --no-pager status btt-run-viewer.service | head -5
