#!/usr/bin/env bash
# Build the headless Dolphin capture runtime from pinned source and install it as
# a self-contained, hash-manifested directory under local/dolphin/.
# Safe to rerun: an installed runtime is never overwritten; a rebuild that
# produces different files is installed under its own identity.
#
#   build_dolphin.sh [--jobs N]
#
# Only the headless frontend is built, with one frontend patch (nogui-movie.patch:
# the headless frontend ignores --movie at this revision). Every library is
# vendored (no pkg-config),
# so the runtime does not change when system libraries are updated; it still
# links the host's glibc and libstdc++, which the manifest records.
set -euo pipefail

REVISION=a9544510468740b77cf06ef28daaa65fe247fd32   # 5.0-21460, the Windows evidence revision
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../../../.." && pwd)"
WORK="$ROOT/build/dolphin"
JOBS="$(nproc)"
[ "${1:-}" = --jobs ] && JOBS="$2"
NINJA="$ROOT/.venv/bin/ninja"
[ -x "$NINJA" ] || { echo "missing $NINJA (run setup_linux_host.sh first)" >&2; exit 1; }
command -v cmake >/dev/null || { echo "cmake is required (apt-get install cmake)" >&2; exit 1; }

# Submodules a headless build compiles; the rest are Windows binaries, GUI or
# features switched off below.
SUBMODULES=(zlib-ng/zlib-ng libspng/libspng fmt/fmt lz4/lz4 xxhash/xxHash enet/enet curl/curl
            cubeb/cubeb libusb/libusb hidapi/hidapi-src spirv_cross/SPIRV-Cross implot/implot
            tinygltf/tinygltf)

mkdir -p "$WORK"
if [ ! -d "$WORK/src/.git" ]; then
    git init -q "$WORK/src"
    git -C "$WORK/src" remote add origin https://github.com/dolphin-emu/dolphin.git
fi
if [ "$(git -C "$WORK/src" rev-parse -q --verify HEAD 2>/dev/null)" != "$REVISION" ]; then
    git -C "$WORK/src" fetch -q --depth 1 origin "$REVISION"
    git -C "$WORK/src" checkout -q --detach FETCH_HEAD
fi
# The source tree is reset to the revision plus the patch, so a stale or edited
# checkout cannot leak into the build.
PATCH="$HERE/nogui-movie.patch"
git -C "$WORK/src" checkout -q -- .
git -C "$WORK/src" apply "$PATCH"
PATCH_SHA="$(sha256sum "$PATCH" | cut -c1-64)"
git -C "$WORK/src" submodule update --init --depth 1 --jobs 8 -q -- "${SUBMODULES[@]/#/Externals/}"

# LINUX_LOCAL_DEV reads Sys/ beside the executable, so the installed directory is
# the whole runtime. hidapi's libusb fallback reads LIBUSB_LIBRARIES, which only a
# system libusb sets; naming the bundled target keeps the build vendored.
cmake -S "$WORK/src" -B "$WORK/out" -G Ninja -DCMAKE_MAKE_PROGRAM="$NINJA" -DCMAKE_BUILD_TYPE=Release \
    -DLINUX_LOCAL_DEV=ON -DENABLE_HEADLESS=ON -DENABLE_QT=OFF -DENABLE_NOGUI=ON -DENABLE_CLI_TOOL=OFF \
    -DENABLE_X11=OFF -DENABLE_EGL=OFF -DENABLE_EVDEV=OFF -DENABLE_SDL=OFF -DENABLE_VULKAN=OFF \
    -DENABLE_ALSA=OFF -DENABLE_PULSEAUDIO=OFF -DENABLE_CUBEB=OFF -DENABLE_LLVM=OFF -DENABLE_TESTS=OFF \
    -DUSE_UPNP=OFF -DUSE_MGBA=OFF -DUSE_DISCORD_PRESENCE=OFF -DUSE_RETRO_ACHIEVEMENTS=OFF \
    -DENABLE_ANALYTICS=OFF -DENABLE_AUTOUPDATE=OFF -DENCODE_FRAMEDUMPS=OFF -DUSE_SANITIZERS=OFF \
    -DUSE_SYSTEM_LIBUSB=OFF -DLIBUSB_LIBRARIES=usb -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
    > "$WORK/configure.log" 2>&1
"$NINJA" -C "$WORK/out" -j "$JOBS" dolphin-emu-nogui > "$WORK/build.log" 2>&1

STAGE="$(mktemp -d "$WORK/stage.XXXXXX")"
trap 'rm -rf "$STAGE"' EXIT
cp "$WORK/out/Binaries/dolphin-emu-nogui" "$STAGE/"
cp -r "$WORK/src/Data/Sys" "$STAGE/Sys"
EXE_SHA="$(sha256sum "$STAGE/dolphin-emu-nogui" | cut -c1-64)"
ID="5.0-21460-linux-${EXE_SHA:0:8}"
DEST="$ROOT/research/target-test/local/dolphin/$ID"
if [ -d "$DEST" ]; then
    echo "$ID already installed at $DEST"
    exit 0
fi
"$ROOT/.venv/bin/python" -I - "$STAGE" "$REVISION" "$EXE_SHA" "$PATCH_SHA" <<'EOF' > "$STAGE.json"
import hashlib, json, os, platform, subprocess, sys
from pathlib import Path
stage, revision, exe, patch = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
files = {p.relative_to(stage).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
         for p in sorted(stage.rglob('*')) if p.is_file()}
first = lambda cmd: subprocess.run(cmd, capture_output=True, text=True).stdout.splitlines()[0]
print(json.dumps({
    'schema': 'btt.dolphin-runtime.v1',
    'source_revision': revision,
    'patches': {'nogui-movie.patch': patch},
    'executable': 'dolphin-emu-nogui',
    'executable_sha256': exe,
    'compiler': first(['g++', '--version']),
    'glibc': platform.libc_ver()[1],
    'shared_libraries': sorted(l.split()[0] for l in subprocess.run(
        ['ldd', str(stage / 'dolphin-emu-nogui')], capture_output=True, text=True).stdout.splitlines()),
    'files': files,
}, indent=1))
EOF
mkdir -p "$(dirname "$DEST")"
mv "$STAGE.json" "$DEST.json"
mv "$STAGE" "$DEST"
trap - EXIT
# Read-only so a trial cannot modify the runtime it is identified by.
chmod -R a-w "$DEST" "$DEST.json"
echo "installed $ID at $DEST"
