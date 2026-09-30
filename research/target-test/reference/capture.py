"""Location and integrity pins of the retained Dolphin captures the native tests read.

The captures are frozen evidence; nothing here regenerates them. Native tests hash-pin
each result.json they use, so a silently edited capture fails loudly instead of
shifting an oracle.
"""
import hashlib
import json
from pathlib import Path

RT = Path(__file__).resolve().parents[1]
REPO = RT.parents[1]
CAPTURE_ROOT = RT / 'local/captures'

PINNED_RESULT_SHA256 = {
    'transition-01': '074ef9ff3a5caf3dea1999dcfa090138c3f46298b58c664fe13f813d5fdd95a4',
    'stable-neutral-01': '527d380f1e0e260de587c0d93dd8c7522f72b83c37d4760ef0c9092403e889ec',
    'platform-numeric-02': '393135e6d46933b915688f2ca7aa33053e2629ad2ed3e2f513a40afd1ca39f67',
    'movement-route-01': '9fa45b99a7bf839a83e15451edee5c3b10720154ca7c2e204e3ba9870048c4a8',
    'movement-route-02': '07590e2fe4e0c9ae4ff535a56cae9b28ef9e1eb77802d9eae10ffd8f74ed32b1',
    'projectile-hit-01': '5ebb23649e77c8a4ef243a484259c73c9599ca16e497b6e317ce3d0a979de600',
    'projectile-hit-02': '92ce014bb5d8d8a3be0ed5561fe0537148e585ada563fcc18c1da2a3bb179f4f',
    'state-edge-control-01': '8ef30c06fd3a852fcc8d64fe2b9d9baeab3b8a5fc02bd8d0c05d5aeeb302d6bf',
    'held-replay-02': 'c041262bbd4cd8550531279856d40b1e7b8cd4154b3668b6be056833861b7aa1',
    'terminal-trace-01': '090c4a4428de65424d9266dcd9fd67d2bcd69639120af8cc1a43cddfa3743b19',
    'terminal-trace-02': 'afc3defadab968f891132e891ed7121d76d1508185e22a34c095e916ce3ba406',
}


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def result_path(name):
    return CAPTURE_ROOT / name / 'result.json'


def load_capture(name):
    """Return a pinned capture's parsed result.json, refusing unpinned or changed files."""
    require(name in PINNED_RESULT_SHA256, f'unpinned capture: {name}')
    path = result_path(name)
    require(digest(path) == PINNED_RESULT_SHA256[name], f'reference hash changed: {path}')
    return json.loads(path.read_text(encoding='utf-8-sig'))
