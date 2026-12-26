#!/usr/bin/env bash
# Dual-mode Debian package builder for LinuxFace Mixer.
#
# Modes:
#   --mode standard        Debian 13+ / Ubuntu 25.04+ .deb using system python3-pyside6.*
#   --mode bundle-pyside6  Ubuntu 24.04 / Linux Mint 22.x .deb bundling PySide6 Essentials + Addons
#
# Outputs:
#   artifacts/packages/linuxface-mixer_<ver>_<arch>.deb
#   artifacts/packages/linuxface-mixer_<ver>+noble_<arch>.deb
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO_ROOT"

MODE="standard"
VER_OVERRIDE=""

usage() {
    cat <<EOF
Usage: $0 [--mode standard|bundle-pyside6] [--version VERSION]

Builds a Debian binary package for LinuxFace Mixer under artifacts/packages/.
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --mode)
            [ $# -ge 2 ] || { echo "Missing value for --mode" >&2; exit 2; }
            MODE="$2"
            shift 2
            ;;
        --version)
            [ $# -ge 2 ] || { echo "Missing value for --version" >&2; exit 2; }
            VER_OVERRIDE="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

case "$MODE" in
    standard|bundle-pyside6) ;;
    *) echo "Invalid --mode '$MODE': expected standard or bundle-pyside6" >&2; exit 2 ;;
esac

if [ -n "$VER_OVERRIDE" ]; then
    BASE_VER="$VER_OVERRIDE"
elif command -v dpkg-parsechangelog >/dev/null 2>&1 && [ -f debian/changelog ]; then
    BASE_VER="$(dpkg-parsechangelog -S Version)"
else
    BASE_VER="0.5.0-1"
fi

if [ "$MODE" = "bundle-pyside6" ]; then
    DEB_VER="${BASE_VER}+noble"
else
    DEB_VER="$BASE_VER"
fi

if command -v dpkg-architecture >/dev/null 2>&1; then
    ARCH="$(dpkg-architecture -qDEB_HOST_ARCH)"
else
    ARCH="$(dpkg --print-architecture)"
fi

if [ -z "${SOURCE_DATE_EPOCH:-}" ]; then
    if command -v dpkg-parsechangelog >/dev/null 2>&1 && [ -f debian/changelog ]; then
        SOURCE_DATE_EPOCH="$(dpkg-parsechangelog -S Timestamp)"
    else
        SOURCE_DATE_EPOCH="$(git log -1 --format=%ct 2>/dev/null || date +%s)"
    fi
fi
export SOURCE_DATE_EPOCH

# Auto-use local build sysroot when host pkg-config lacks PipeWire or libusb dev packages.
if ! pkg-config --exists libpipewire-0.3 libusb-1.0 2>/dev/null && \
   [ -d "$REPO_ROOT/artifacts/build-sysroot/pkgconfig" ]; then
    export PKG_CONFIG_PATH="$REPO_ROOT/artifacts/build-sysroot/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
fi

# Compile engine with Debian hardening flags.
if command -v dpkg-buildflags >/dev/null 2>&1; then
    eval "$(DEB_BUILD_MAINT_OPTIONS=hardening=+all dpkg-buildflags --export=sh)"
    BUILD_CFLAGS="${CFLAGS:-} ${CPPFLAGS:-} -Wall -Wextra -Wno-unused-parameter"
    BUILD_LDFLAGS="${LDFLAGS:-}"
else
    BUILD_CFLAGS="-O2 -fPIE -fstack-protector-strong -D_FORTIFY_SOURCE=2 -Wall -Wextra -Wno-unused-parameter"
    BUILD_LDFLAGS="-pie -Wl,-z,relro -Wl,-z,now"
fi

rm -f engine/openface-mixer-engine
make engine CFLAGS="$BUILD_CFLAGS" LDFLAGS="$BUILD_LDFLAGS"

PKG_OUT_DIR="$REPO_ROOT/artifacts/packages"
mkdir -p "$PKG_OUT_DIR"
STAGE="$PKG_OUT_DIR/_stage-${MODE}-$$"
OUT_DEB="$PKG_OUT_DIR/linuxface-mixer_${DEB_VER}_${ARCH}.deb"

cleanup() {
    rm -rf "$STAGE"
}
trap cleanup EXIT

mkdir -p "$STAGE"

# Stage base installation via scripts/install.sh in DESTDIR mode.
DESTDIR="$STAGE" PREFIX=/usr OPENFACE_PKG=none ./scripts/install.sh

# Ensure PNG icons (48, 128, 256) exist even if install.sh ran without QtSvg in PATH.
if [ -f openface_mixer/linuxface-mixer.svg ]; then
    ICON_SRC="openface_mixer/linuxface-mixer.svg"
else
    ICON_SRC="openface_mixer/openface-mixer.svg"
fi
ICON_PY=""
if [ -x "$REPO_ROOT/.venv/bin/python3" ]; then
    ICON_PY="$REPO_ROOT/.venv/bin/python3"
elif command -v python3 >/dev/null 2>&1; then
    ICON_PY="python3"
fi
if [ -n "$ICON_PY" ]; then
    QT_QPA_PLATFORM=offscreen "$ICON_PY" - "$ICON_SRC" "$STAGE/usr/share/icons/hicolor" <<'PY' 2>/dev/null || true
import os
import sys
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

svg_path, out_base = sys.argv[1], sys.argv[2]
app = QGuiApplication([])
renderer = QSvgRenderer(svg_path)
if not renderer.isValid():
    sys.exit(0)
for size in (48, 128, 256):
    dest_dir = os.path.join(out_base, f"{size}x{size}", "apps")
    os.makedirs(dest_dir, exist_ok=True)
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    renderer.render(painter)
    painter.end()
    img.save(os.path.join(dest_dir, "linuxface-mixer.png"), "PNG")
PY
fi

# Install manpages (compressed reproducibly) and compatibility aliases.
mkdir -p "$STAGE/usr/share/man/man1"
gzip -9nc packaging/deb/linuxface-mixer.1 > "$STAGE/usr/share/man/man1/linuxface-mixer.1.gz"
gzip -9nc packaging/deb/openface-mixer-engine.1 > "$STAGE/usr/share/man/man1/openface-mixer-engine.1.gz"
ln -sfn linuxface-mixer.1.gz "$STAGE/usr/share/man/man1/linuxmix.1.gz"
ln -sfn linuxface-mixer.1.gz "$STAGE/usr/share/man/man1/openface-mixer.1.gz"
ln -sfn openface-mixer-engine.1.gz "$STAGE/usr/share/man/man1/linuxface-mixer-engine.1.gz"
ln -sfn openface-mixer-engine.1.gz "$STAGE/usr/share/man/man1/linuxmix-engine.1.gz"

# Install Debian package documentation (copyright and changelog).
mkdir -p "$STAGE/usr/share/doc/linuxface-mixer"
install -Dm644 debian/copyright "$STAGE/usr/share/doc/linuxface-mixer/copyright"
gzip -9nc debian/changelog > "$STAGE/usr/share/doc/linuxface-mixer/changelog.Debian.gz"

# Resolve shared library dependencies for the native C engine binary.
SHLIBS_DEPS=""
if command -v dpkg-shlibdeps >/dev/null 2>&1; then
    SHLIBS_DEPS="$(dpkg-shlibdeps -O "$STAGE/usr/bin/openface-mixer-engine" 2>/dev/null | sed -n 's/^shlibs:Depends=//p' | head -n 1 || true)"
fi

# Strip debug symbols from the native C engine binary for Debian Policy compliance.
if command -v strip >/dev/null 2>&1; then
    strip --strip-unneeded "$STAGE/usr/bin/openface-mixer-engine"
fi

# Bundle relocatable PySide6 (Essentials + Addons for QML/Quick/QtCanvasPainter) venv for Noble mode.
if [ "$MODE" = "bundle-pyside6" ]; then
    SYS_PY="$(command -v python3)"
    PY_XY="$("$SYS_PY" -c 'import sys; print(f"python{sys.version_info.major}.{sys.version_info.minor}")')"
    PY_VER="$("$SYS_PY" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")')"
    VENV_STAGE="$STAGE/usr/lib/linuxface-mixer/venv"
    VENV_SITE="$VENV_STAGE/lib/$PY_XY/site-packages"
    mkdir -p "$VENV_STAGE/bin" "$VENV_SITE"

    cat > "$VENV_STAGE/pyvenv.cfg" <<CFG
home = /usr/bin
include-system-site-packages = false
version = $PY_VER
CFG
    ln -sfn /usr/bin/python3 "$VENV_STAGE/bin/python3"
    ln -sfn python3 "$VENV_STAGE/bin/python"

    REPO_SITE="$REPO_ROOT/.venv/lib/$PY_XY/site-packages"
    if [ -d "$REPO_SITE/PySide6" ] && [ -d "$REPO_SITE/shiboken6" ] && \
       compgen -G "$REPO_SITE/pyside6_addons-*.dist-info" >/dev/null; then
        SRC_SITE="$REPO_SITE"
    else
        TMP_VENV="$STAGE/_pip-venv"
        "$SYS_PY" -m venv "$TMP_VENV"
        "$TMP_VENV/bin/pip" install --no-cache-dir "PySide6-Essentials==6.12.1" "PySide6-Addons==6.12.1"
        SRC_SITE="$TMP_VENV/lib/$PY_XY/site-packages"
    fi

    # Copy PySide6 Essentials, Addons (QtCanvasPainter/QML/Quick/StyleKit), and shiboken6.
    for item in "$SRC_SITE"/PySide6 "$SRC_SITE"/pyside6_essentials-*.dist-info \
                "$SRC_SITE"/pyside6_addons-*.dist-info \
                "$SRC_SITE"/shiboken6 "$SRC_SITE"/shiboken6-*.dist-info; do
        [ -e "$item" ] || continue
        cp -a "$item" "$VENV_SITE/"
    done
    rm -rf "$STAGE/_pip-venv"

    # Point launcher at the bundled relocatable Python interpreter.
    # scripts/install.sh already creates linuxmix and openface-mixer compat symlinks.
    cat > "$STAGE/usr/bin/linuxface-mixer" <<'SH'
#!/bin/sh
PYTHONPATH="/usr/share/openface-mixer${PYTHONPATH:+:$PYTHONPATH}" exec /usr/lib/linuxface-mixer/venv/bin/python3 -m openface_mixer "$@"
SH
    chmod 755 "$STAGE/usr/bin/linuxface-mixer"
fi

# Strip any Python bytecode caches or accidental stray config files.
find "$STAGE" -name __pycache__ -prune -exec rm -rf {} +
find "$STAGE" -name '*.pyc' -delete
find "$STAGE" -name 'c.conf' -delete

# Build merged, deduplicated Depends line.
merge_deps() {
    python3 - "$@" <<'PY'
import sys
seen = set()
ordered = []
for raw in sys.argv[1:]:
    for part in raw.split(","):
        item = part.strip()
        if not item:
            continue
        pkg = item.split()[0]
        if pkg not in seen:
            seen.add(pkg)
            ordered.append(item)
print(", ".join(ordered))
PY
}

if [ "$MODE" = "bundle-pyside6" ]; then
    DEPENDS="$(merge_deps \
        "$SHLIBS_DEPS" \
        "libpipewire-0.3-0t64, libusb-1.0-0, libxcb-cursor0, libegl1, libgl1, libxkbcommon0, libfontconfig1, libdbus-1-3, alsa-utils, pulseaudio-utils, hicolor-icon-theme, python3 (>= 3.10)")"
else
    DEPENDS="$(merge_deps \
        "$SHLIBS_DEPS" \
        "alsa-utils, hicolor-icon-theme, pulseaudio-utils, python3 (>= 3.10), python3-pyside6.qtnetwork, python3-pyside6.qtqml, python3-pyside6.qtquick, python3-pyside6.qtsvg, python3-pyside6.qtwidgets")"
fi

INSTALLED_SIZE="$(du -sk "$STAGE" | awk '{print $1}')"

mkdir -p "$STAGE/DEBIAN"
cat > "$STAGE/DEBIAN/control" <<EOF
Package: linuxface-mixer
Version: $DEB_VER
Architecture: $ARCH
Maintainer: LinuxFace Mixer Contributors <linuxface-mixer@users.noreply.github.com>
Installed-Size: $INSTALLED_SIZE
Provides: openface-mixer, linuxmix
Replaces: openface-mixer, linuxmix
Depends: $DEPENDS
Recommends: pipewire, pipewire-bin, pipewire-pulse, udev, wireplumber
Suggests: python3-rtmidi
Section: sound
Priority: optional
Homepage: https://github.com/kordax/LinuxFace-Mixer
Description: Hardware DSP mixer and routing console for RME audio interfaces
 LinuxFace Mixer (fork of Openface Mixer) provides a TotalMix-style
 hardware DSP mixing, routing, preamp, Room EQ, effects, Control Room
 monitoring, and PipeWire Desktop Audio console with a Qt 6.12 QML GPU
 console for RME audio interfaces on Linux.
 .
 Based on Openface Mixer by Thomas Nelson (MIT license):
 https://github.com/thomas-nelson23/Openface-Mixer
 .
 Supported interfaces include RME Fireface UCX II, Fireface 802, UFX,
 UFX II, UFX III, UFX+, Fireface 800/400, Digiface USB, and HDSPe PCIe
 cards (RayDAT, AIO, AIO Pro, AES).
EOF

# Install non-empty maintainer scripts (strip #DEBHELPER# placeholders for direct dpkg-deb build).
for script in postinst prerm postrm; do
    sed '/^#DEBHELPER#$/d' "debian/linuxface-mixer.${script}" > "$STAGE/DEBIAN/${script}"
    if ! grep -vqE '^[[:space:]]*(#.*|set -e)?$' "$STAGE/DEBIAN/${script}"; then
        rm -f "$STAGE/DEBIAN/${script}"
    else
        chmod 0755 "$STAGE/DEBIAN/${script}"
    fi
done

# Generate deterministic md5sums for all non-DEBIAN regular files.
(
    cd "$STAGE"
    find . -path ./DEBIAN -prune -o -type f -print | LC_ALL=C sort | sed 's|^\./||' | xargs -r md5sum > DEBIAN/md5sums
)
chmod 0644 "$STAGE/DEBIAN/control" "$STAGE/DEBIAN/md5sums"

# Normalize permissions and clamp timestamps to SOURCE_DATE_EPOCH.
chmod -R go=rX,u+w "$STAGE"
chmod 0755 "$STAGE/DEBIAN"
for script in postinst prerm postrm; do
    [ -f "$STAGE/DEBIAN/${script}" ] && chmod 0755 "$STAGE/DEBIAN/${script}"
done
chmod 0644 "$STAGE/DEBIAN/control" "$STAGE/DEBIAN/md5sums"
find "$STAGE" -print0 | xargs -0r touch -h -d "@$SOURCE_DATE_EPOCH"

dpkg-deb --root-owner-group --build "$STAGE" "$OUT_DEB"
echo "Built: $OUT_DEB"
