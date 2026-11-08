#!/usr/bin/env bash
# Bootstrap or re-check a Linux host for the Target Test native harness.
# Safe to rerun: without flags it only checks and creates the repository .venv.
# See research/target-test/devbox.md for the migration it belongs to.
#
#   setup_linux_host.sh [--install-packages] [--learn] [--build-decomp] [--dolphin] [--jobs N]
#
#   --install-packages  apt-get install the missing system packages (uses sudo)
#   --learn             also install requirements-learn.txt from the CPU torch index
#   --build-decomp      run configure.py + ninja when the original objects are missing
#   --dolphin           build and install the headless capture runtime (linux-host/build_dolphin.sh)
#   --jobs N            ninja parallelism (default: nproc)
#
# Game data comes from the ISO in research/target-test/resources/: main.dol and
# local/extracted are copied out with the decomp's pinned dtk.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
TT="$ROOT/research/target-test"
cd "$ROOT" || exit 1

INSTALL=0 LEARN=0 DECOMP=0 DOLPHIN=0 JOBS="$(nproc)"
while [ $# -gt 0 ]; do
    case "$1" in
        --install-packages) INSTALL=1 ;;
        --learn) LEARN=1 ;;
        --build-decomp) DECOMP=1 ;;
        --dolphin) DOLPHIN=1 ;;
        --jobs) JOBS="$2"; shift ;;
        *) sed -n '2,13p' "$0"; exit 2 ;;
    esac
    shift
done

FAILURES=()
ok() { printf 'ok    %s\n' "$*"; }
warn() { printf 'warn  %s\n' "$*"; }
fail() { printf 'FAIL  %s\n' "$*"; FAILURES+=("$*"); }
section() { printf '\n== %s\n' "$*"; }

section "Platform"
if [ "$(uname -m)" = x86_64 ]; then
    ok "x86-64"
else
    # The native build assumes x86-64 data layout and signed char.
    fail "architecture $(uname -m) is unsupported; the harness targets Linux x86-64"
fi
[ -r /etc/os-release ] && ok "$(. /etc/os-release && echo "$PRETTY_NAME")"
case "$(stat -f -c %T "$ROOT" 2>/dev/null)" in
    v9fs|9p|fuseblk|cifs|smb2|nfs*) warn "checkout is on a network or 9p filesystem; builds will be slow (native/README.md#checkout-filesystem)" ;;
esac

section "System packages"
missing=()
command -v gcc >/dev/null || missing+=(build-essential)
command -v git >/dev/null || missing+=(git)
command -v rsync >/dev/null || missing+=(rsync)
command -v python3 >/dev/null || missing+=(python3)
python3 -c 'import ensurepip, venv' 2>/dev/null || missing+=(python3-venv)
command -v cmake >/dev/null || missing+=(cmake)
if [ ${#missing[@]} -gt 0 ]; then
    if [ $INSTALL = 1 ]; then
        sudo apt-get update && sudo apt-get install -y "${missing[@]}" || fail "apt-get install ${missing[*]}"
    else
        fail "missing packages: ${missing[*]} (rerun with --install-packages or apt-get install them)"
    fi
else
    ok "gcc, git, rsync, python3, venv, cmake"
fi
command -v ffmpeg >/dev/null && ok "ffmpeg (DTM video export only)" || warn "no ffmpeg (needed only for DTM video export)"

section "Toolchain identity"
if command -v gcc >/dev/null; then
    gcc_line="$(gcc --version | head -n1)"
    glibc_line="$(ldd --version 2>/dev/null | head -n1)"
    ok "$gcc_line"
    ok "$glibc_line"
    ok "$(python3 --version)"
    probe="$(mktemp -d)"
    printf 'int main(void){volatile int a[2]={0,1};return a[1]-1;}\n' > "$probe/p.c"
    if gcc -O1 -fsanitize=address,undefined -fno-sanitize-recover=all "$probe/p.c" -o "$probe/p" 2>"$probe/err" && "$probe/p"; then
        ok "gcc builds and runs ASan/UBSan programs"
    else
        fail "gcc cannot build ASan/UBSan programs (the gate's sanitized tier needs libasan and libubsan): $(head -n3 "$probe/err")"
    fi
    rm -rf "$probe"
fi

section "Python environment"
if [ ! -x .venv/bin/python ]; then
    python3 -m venv .venv && ok "created .venv" || fail "python3 -m venv .venv"
fi
if [ -x .venv/bin/python ]; then
    .venv/bin/python -m pip install -q -r "$TT/requirements.txt" && ok "requirements.txt installed" \
        || fail "requirements.txt did not install into .venv (pins: $(grep -v '^#' "$TT/requirements.txt" | tr '\n' ' '))"
    if [ $LEARN = 1 ]; then
        .venv/bin/python -m pip install -q --index-url https://download.pytorch.org/whl/cpu \
            --extra-index-url https://pypi.org/simple -r "$TT/requirements-learn.txt" \
            && ok "requirements-learn.txt installed (CPU torch)" \
            || fail "requirements-learn.txt did not install; a pin may have no wheel for $(.venv/bin/python --version). Report it rather than changing pins silently"
    fi
fi

section "Game data from the ISO"
ISO="$(ls "$TT"/resources/*.iso 2>/dev/null | head -n1)"
DTK=build/tools/dtk
if [ -z "$ISO" ]; then
    fail "no ISO in $TT/resources/ (SHA-256 0de05981a34156b9cedcef73c73d4244ac05cf6149ab3c9cfed917698819e464)"
else
    if [ ! -x "$DTK" ]; then
        mkdir -p build/tools
        dtk_tag="$(python3 -c 'import json;print(json.load(open("flake.lock"))["nodes"]["decomp-toolkit"]["original"]["ref"])')"
        python3 tools/download_tool.py dtk "$DTK" --tag "$dtk_tag" >/dev/null || fail "dtk download"
    fi
    # --no-decompress keeps files byte-identical to the disc.
    if [ ! -f orig/GALE01/sys/main.dol ]; then
        "$DTK" vfs cp --no-decompress -q "$ISO:sys/main.dol" orig/GALE01/sys/main.dol || fail "extract main.dol"
    fi
    if [ ! -d "$TT/local/extracted/files" ]; then
        mkdir -p "$TT/local/extracted/files" "$TT/local/extracted/sys"
        "$DTK" vfs cp --no-decompress -q "$ISO:files/" "$TT/local/extracted/files/" \
            && "$DTK" vfs cp --no-decompress -q "$ISO:sys/" "$TT/local/extracted/sys/" || fail "extract the disc filesystem"
    fi
    ok "main.dol and local/extracted from $(basename "$ISO") (verified below by check_local.py)"
fi

section "Original decomp build"
if [ ! -d build/GALE01/obj ] || [ ! -x build/binutils/powerpc-eabi-objdump ]; then
    if [ $DECOMP = 1 ] && [ -f orig/GALE01/sys/main.dol ]; then
        .venv/bin/python configure.py --ninja .venv/bin/ninja --no-always-apply --no-progress \
            && .venv/bin/ninja -j "$JOBS" && ok "original build complete" || fail "original decomp build failed"
    else
        fail "build/GALE01/obj or build/binutils is missing; the numeric audit needs them (place orig/GALE01/sys/main.dol, rerun with --build-decomp)"
    fi
else
    ok "build/GALE01/obj and build/binutils present"
fi

section "Dolphin capture runtime"
if [ $DOLPHIN = 1 ]; then
    "$HERE/linux-host/build_dolphin.sh" --jobs "$JOBS" || fail "Dolphin runtime build"
fi
if ls -d "$TT"/local/dolphin/*/dolphin-emu-nogui >/dev/null 2>&1; then
    ok "runtime(s): $(cd "$TT/local/dolphin" && ls -d */ | tr -d / | tr '\n' ' ')"
else
    warn "no Dolphin runtime under local/dolphin (rerun with --dolphin)"
fi

section "Local data"
if [ -x .venv/bin/python ]; then
    .venv/bin/python "$HERE/check_local.py" || fail "check_local.py found problems (see above)"
fi

section "Summary"
if [ ${#FAILURES[@]} -eq 0 ]; then
    ok "host ready; next run native/gate.py"
    exit 0
fi
printf '%s failure(s):\n' "${#FAILURES[@]}"
printf '  - %s\n' "${FAILURES[@]}"
exit 1
