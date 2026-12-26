#!/usr/bin/env bash
# Verify a built LinuxFace Mixer .deb package (metadata, contents, ownership, desktop entry,
# systemd user units, ELF hardening flags, and lintian diagnostics).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO_ROOT"

if [ $# -ge 1 ]; then
    DEB="$1"
else
    DEB="$(ls -t artifacts/packages/linuxface-mixer_*.deb 2>/dev/null | head -n 1 || true)"
fi

if [ -z "$DEB" ] || [ ! -f "$DEB" ]; then
    echo "Usage: $0 <path/to/linuxface-mixer_*.deb>" >&2
    exit 2
fi

FAIL=0
fail() {
    echo "FAIL: $*" >&2
    FAIL=1
}
pass() {
    echo "PASS: $*"
}

echo "=== Verifying $DEB ==="

echo
echo "--- dpkg-deb --info ---"
dpkg-deb --info "$DEB"

echo
echo "--- Checking dpkg-deb --contents ---"
CONTENTS="$(dpkg-deb --contents "$DEB")"

if printf '%s\n' "$CONTENTS" | grep -E '__pycache__|\.pyc$' >/dev/null; then
    fail "Package contains Python bytecode cache (__pycache__ or .pyc)"
else
    pass "No __pycache__ or .pyc files"
fi

if printf '%s\n' "$CONTENTS" | grep -E '(^|/)c\.conf$' >/dev/null; then
    fail "Package contains stray c.conf"
else
    pass "No stray c.conf"
fi

NON_ROOT="$(printf '%s\n' "$CONTENTS" | awk '$2 != "root/root" { print $0 }' || true)"
if [ -n "$NON_ROOT" ]; then
    fail "Non-root ownership found in archive:"
    printf '%s\n' "$NON_ROOT" >&2
else
    pass "All archive entries owned by root/root"
fi

for req in \
    './usr/bin/linuxface-mixer' \
    './usr/bin/linuxmix' \
    './usr/bin/openface-mixer' \
    './usr/bin/openface-mixer-engine' \
    './usr/bin/linuxface-mixer-engine' \
    './usr/bin/linuxmix-engine' \
    './usr/share/applications/linuxface-mixer.desktop' \
    './usr/share/icons/hicolor/scalable/apps/linuxface-mixer.svg' \
    './usr/share/openface-mixer/install-source' \
    './usr/share/openface-mixer/openface_mixer/qml/Main.qml' \
    './usr/share/openface-mixer/openface_mixer/qml/SettingsWindow.qml' \
    './usr/share/openface-mixer/openface_mixer/qml/MiniMixer.qml' \
    './usr/share/openface-mixer/openface_mixer/qml/designs/Design01ObsidianVector.qml' \
    './usr/share/openface-mixer/openface_mixer/qml/designs/Design02Ucx2Faceplate.qml' \
    './usr/share/openface-mixer/openface_mixer/qml/designs/Design03CopperAnalog.qml' \
    './usr/share/openface-mixer/openface_mixer/qml/designs/Design04CacaoEspresso.qml' \
    './usr/share/openface-mixer/openface_mixer/qml/designs/Design05HorizontalBlade.qml' \
    './usr/share/openface-mixer/openface_mixer/qml/designs/Design06SwitchpointGhost.qml' \
    './usr/share/openface-mixer/openface_mixer/qml/designs/Design07FocusInspector.qml' \
    './usr/lib/udev/rules.d/70-rme-digiface.rules' \
    './usr/lib/udev/rules.d/70-rme-fireface.rules' \
    './usr/lib/systemd/user/openface-mixer-engine.service' \
    './usr/lib/systemd/user/openface-mixer-engine@.service'
do
    if printf '%s\n' "$CONTENTS" | awk '{print $6}' | grep -Fx "$req" >/dev/null; then
        pass "Present: $req"
    else
        fail "Missing expected path: $req"
    fi
done

EXTRACT="$REPO_ROOT/artifacts/packages/_verify-$$"
trap 'rm -rf "$EXTRACT"' EXIT
mkdir -p "$EXTRACT"
dpkg-deb -x "$DEB" "$EXTRACT"

if [ "$(cat "$EXTRACT/usr/share/openface-mixer/install-source" 2>/dev/null)" = "package" ]; then
    pass "install-source equals 'package'"
else
    fail "install-source does not equal 'package'"
fi

echo
echo "--- desktop-file-validate ---"
if command -v desktop-file-validate >/dev/null 2>&1; then
    if desktop-file-validate "$EXTRACT/usr/share/applications/linuxface-mixer.desktop"; then
        pass "desktop-file-validate passed for linuxface-mixer.desktop"
    else
        fail "desktop-file-validate failed for linuxface-mixer.desktop"
    fi
else
    echo "WARN: desktop-file-validate not installed"
fi

echo
echo "--- systemd-analyze --user verify ---"
for unit in openface-mixer-engine.service openface-mixer-engine@.service; do
    unit_path="$EXTRACT/usr/lib/systemd/user/$unit"
    if grep -q '@BINDIR@' "$unit_path"; then
        fail "$unit still contains unexpanded @BINDIR@"
    elif grep -q 'ExecStart="/usr/bin/openface-mixer-engine"' "$unit_path"; then
        pass "$unit has rendered /usr/bin/openface-mixer-engine"
    else
        fail "$unit missing expected ExecStart=\"/usr/bin/openface-mixer-engine\""
    fi
done
if command -v systemd-analyze >/dev/null 2>&1; then
    sa_out="$(systemd-analyze verify \
        "$EXTRACT/usr/lib/systemd/user/openface-mixer-engine.service" \
        "$EXTRACT/usr/lib/systemd/user/openface-mixer-engine@.service" 2>&1 || true)"
    if [ -n "$sa_out" ]; then
        echo "$sa_out"
        real_errs="$(printf '%s\n' "$sa_out" | grep -v 'Command /usr/bin/openface-mixer-engine is not executable' | grep -v 'is not installed' | grep -E 'Failed|Unknown|Invalid|Syntax|fatal error|bad unit file setting' || true)"
        if [ -n "$real_errs" ]; then
            fail "systemd-analyze reported unit errors"
        else
            pass "systemd-analyze unit syntax OK"
        fi
    else
        pass "systemd-analyze --user verify passed cleanly"
    fi
else
    echo "WARN: systemd-analyze not installed"
fi

echo
echo "--- readelf hardening checks ---"
ENGINE_BIN="$EXTRACT/usr/bin/openface-mixer-engine"
if command -v readelf >/dev/null 2>&1; then
    if readelf -h "$ENGINE_BIN" | grep -Eq 'Type:[[:space:]]+DYN'; then
        pass "PIE enabled (ELF Type: DYN)"
    else
        fail "PIE not enabled on openface-mixer-engine"
    fi
    if readelf -l "$ENGINE_BIN" | grep -q 'GNU_RELRO' && \
       readelf -d "$ENGINE_BIN" | grep -Eq 'BIND_NOW|NOW'; then
        pass "Full RELRO enabled (GNU_RELRO + BIND_NOW)"
    else
        fail "Full RELRO not enabled on openface-mixer-engine"
    fi
    if readelf -l "$ENGINE_BIN" | awk '/GNU_STACK/ { getline; print }' | grep -q 'RWE'; then
        fail "Executable stack detected (GNU_STACK RWE)"
    else
        pass "NX stack enabled (non-executable GNU_STACK)"
    fi
    if readelf --dyn-syms "$ENGINE_BIN" | grep -q '__stack_chk_fail'; then
        pass "Stack protector enabled (__stack_chk_fail present)"
    else
        echo "INFO: __stack_chk_fail not referenced in dynamic symbols"
    fi
    if readelf --dyn-syms "$ENGINE_BIN" | grep -Eq '__[a-z0-9_]+_chk(@|$)'; then
        pass "Fortify source symbols present (*_chk)"
    else
        echo "INFO: no *_chk fortify symbols detected"
    fi
else
    echo "WARN: readelf not installed"
fi

echo
echo "--- lintian -i -I ---"
if command -v lintian >/dev/null 2>&1; then
    set +e
    LINT_OUT="$(lintian -i -I "$DEB" 2>&1)"
    LINT_RC=$?
    set -e
    printf '%s\n' "$LINT_OUT"
    if [ "$LINT_RC" -ne 0 ]; then
        # Check whether lintian reported actual E: errors vs warnings/info.
        if printf '%s\n' "$LINT_OUT" | grep -q '^E: '; then
            echo "NOTE: lintian reported error tags above (rc=$LINT_RC)."
            # For standard mode, any lintian E: tag is a hard failure.
            if [[ "$DEB" != *"+noble_"* ]]; then
                fail "lintian reported errors on standard .deb"
            fi
        fi
    else
        pass "lintian -i -I exited 0"
    fi
else
    echo "WARN: lintian not installed"
fi

echo
if [ "$FAIL" -ne 0 ]; then
    echo "Verification FAILED for $DEB" >&2
    exit 1
fi
echo "Verification PASSED for $DEB"
