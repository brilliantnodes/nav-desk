#!/usr/bin/env bash
# Run NAV Desk's direct-mode tests on GenVM v0.6 against the Bradbury build
# (pattern of coupon-cover/tools/test_v6.sh). GenVM v0.6.0-rc17 is the version Bradbury Phase 3 runs.
#
#   python3 tools/port_bradbury.py contracts/nav_desk.py bradbury/build/nav_desk.py --phase3
#   tools/test_v6.sh /home/claude/lcc-venv06
#
# Same test files as on Studio (GenVM v0.2); a scratch copy swaps in tests/conftest_v6.py.
set -euo pipefail
VENV="${1:?path to a virtualenv with genlayer-test 0.30.0rc2}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
(cd "$ROOT" && tar -cf - contracts tests tools bradbury model examples gltest.config.yaml) | tar -xf - -C "$TMP"
cp "$TMP/tests/conftest_v6.py" "$TMP/tests/direct/conftest.py"
cd "$TMP"
GENVM_VERSION="${GENVM_VERSION:-v0.6.0-rc17}" ND_CONTRACT="${ND_BUILD:-bradbury/build/nav_desk.py}" PYTHONPATH=. \
  "$VENV/bin/python" -m pytest tests/direct -q -p no:cacheprovider "${@:2}"
rc=$?
cp examples/full-day-settle-v06.json "$ROOT/examples/" 2>/dev/null || true
exit $rc
