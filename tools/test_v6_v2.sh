#!/usr/bin/env bash
# Run every direct-mode test on GenVM v0.6.0-rc17 against the Bradbury build of v2 (packed by default;
# ND_BUILD=bradbury/build/nav_desk_v2.unpacked.py for the unpacked one). v1 tests and v2 tests both point at it.
#   python3 tools/port_bradbury.py contracts/nav_desk_v2.py bradbury/build/nav_desk_v2.py --phase3 --pack
#   tools/test_v6_v2.sh /home/claude/lcc-venv06
set -euo pipefail
VENV="${1:?path to a virtualenv with genlayer-test 0.30.0rc2}"; ROOT="$(cd "$(dirname "$0")/.." && pwd)"; TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
(cd "$ROOT" && tar -cf - contracts tests tools bradbury model examples gltest.config.yaml) | tar -xf - -C "$TMP"
cp "$TMP/tests/conftest_v6.py" "$TMP/tests/direct/conftest.py"
cd "$TMP"
GENVM_VERSION=v0.6.0-rc17 ND_CONTRACT=${ND_BUILD:-bradbury/build/nav_desk_v2.py} ND_CONTRACT_V2=${ND_BUILD:-bradbury/build/nav_desk_v2.py} PYTHONPATH=. "$VENV/bin/python" -m pytest tests/direct -q -p no:cacheprovider
