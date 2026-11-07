#!/usr/bin/env bash
# Run Target Test Python entry points under the reference toolchain container
# (Containerfile beside this script). See research/target-test/devbox.md.
#
#   reference_toolchain.sh build                 # build or refresh the image
#   reference_toolchain.sh identity              # print gcc, glibc and Python versions
#   reference_toolchain.sh run <python args...>  # e.g. run -B research/target-test/native/gate.py --out-root build/ref-gate-01
#
# The checkout is mounted at its host path so recorded and cached paths agree,
# and the process runs as the invoking user so build outputs stay theirs.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../../../.." && pwd)"
IMAGE="${BTT_REFERENCE_IMAGE:-btt-reference-toolchain:jammy}"

engine() {
    if command -v podman >/dev/null 2>&1; then echo podman
    elif command -v docker >/dev/null 2>&1; then echo docker
    else echo "neither podman nor docker is installed" >&2; exit 2
    fi
}

container() {
    local tool user
    tool="$(engine)"
    if [ "$tool" = podman ]; then user=(--userns=keep-id); else user=(--user "$(id -u):$(id -g)"); fi
    # The digest memo keys files by absolute path and (size, mtime); system
    # headers share paths with the host's but not contents, so hash afresh.
    "$tool" run --rm "${user[@]}" -e HOME=/tmp -e BTT_NO_DIGEST_CACHE=1 \
        -v "$ROOT:$ROOT" -w "$ROOT" "$IMAGE" "$@"
}

case "${1:-}" in
    build)
        # A minimal context: research/target-test would send all of local/.
        context="$(mktemp -d)"
        trap 'rm -rf "$context"' EXIT
        cp "$HERE/Containerfile" "$ROOT/research/target-test/requirements.txt" "$context/"
        "$(engine)" build -t "$IMAGE" -f "$context/Containerfile" "$context"
        ;;
    identity)
        container sh -c 'gcc --version | head -n1; ldd --version | head -n1; /opt/venv/bin/python --version'
        ;;
    run)
        shift
        container /opt/venv/bin/python "$@"
        ;;
    *)
        sed -n '2,9p' "$0" >&2
        exit 2
        ;;
esac
