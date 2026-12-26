#!/usr/bin/env bash
# Non-interactive local user install for LinuxFace Mixer (zero root required for UCX II and
# Class Compliant USB RME interfaces). Installs into ~/.local (or PREFIX).
set -euo pipefail
cd "$(dirname "$0")/.."

REPO_ROOT="$PWD"
PREFIX="${PREFIX:-$HOME/.local}"
case "$PREFIX" in /*) ;; *) echo "PREFIX must be an absolute path" >&2; exit 1 ;; esac

SHARE="$PREFIX/share/linuxface-mixer"
VENV_DEST="$SHARE/venv"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}"
UNIT_DIR="$CONFIG/systemd/user"

# Auto-use local build sysroot when host pkg-config lacks PipeWire or libusb dev files.
if ! pkg-config --exists libpipewire-0.3 libusb-1.0 2>/dev/null && \
   [ -d "$REPO_ROOT/artifacts/build-sysroot/pkgconfig" ]; then
    export PKG_CONFIG_PATH="$REPO_ROOT/artifacts/build-sysroot/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
fi

make engine

bindir=$(printf '%s' "$PREFIX/bin" | sed 's/[&|\\]/\\&/g')
fill() {
    install -Dm644 /dev/null "$2"
    sed "s|@BINDIR@|$bindir|g" "$1" > "$2"
}

# Install engine binary and compatibility symlinks.
install -Dm755 engine/openface-mixer-engine "$PREFIX/bin/openface-mixer-engine"
ln -sfn openface-mixer-engine "$PREFIX/bin/linuxface-mixer-engine"
ln -sfn openface-mixer-engine "$PREFIX/bin/linuxmix-engine"

# Copy Python application cleanly (no __pycache__).
mkdir -p "$SHARE"
rm -rf "$SHARE/openface_mixer"
cp -r openface_mixer "$SHARE/openface_mixer"
find "$SHARE/openface_mixer" -name __pycache__ -prune -exec rm -rf {} +
find "$SHARE/openface_mixer" -name '*.pyc' -delete

# Record source checkout and commit for reference.
if commit=$(git rev-parse HEAD 2>/dev/null); then
    printf '%s\n%s\n' "$REPO_ROOT" "$commit" > "$SHARE/install-source"
fi

# Provision a standalone user venv at ~/.local/share/linuxface-mixer/venv when repo .venv has PySide6,
# copying PySide6-Essentials, PySide6-Addons (QtCanvasPainter/QML/Quick/StyleKit), and shiboken6.
SYS_PY=$(command -v python3)
PY_XY=$("$SYS_PY" -c 'import sys; print(f"python{sys.version_info.major}.{sys.version_info.minor}")')
PY_VER=$("$SYS_PY" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")')
REPO_SITE="$REPO_ROOT/.venv/lib/$PY_XY/site-packages"
if [ -d "$REPO_SITE/PySide6" ] && [ -d "$REPO_SITE/shiboken6" ]; then
    rm -rf "$VENV_DEST"
    mkdir -p "$VENV_DEST/bin" "$VENV_DEST/lib/$PY_XY/site-packages"
    cat > "$VENV_DEST/pyvenv.cfg" <<CFG
home = /usr/bin
include-system-site-packages = false
version = $PY_VER
CFG
    ln -sfn "$SYS_PY" "$VENV_DEST/bin/python3"
    ln -sfn python3 "$VENV_DEST/bin/python"
    for item in "$REPO_SITE"/PySide6 "$REPO_SITE"/pyside6_essentials-*.dist-info \
                "$REPO_SITE"/pyside6_addons-*.dist-info \
                "$REPO_SITE"/shiboken6 "$REPO_SITE"/shiboken6-*.dist-info; do
        [ -e "$item" ] || continue
        cp -a "$item" "$VENV_DEST/lib/$PY_XY/site-packages/"
    done
    find "$VENV_DEST" -name __pycache__ -prune -exec rm -rf {} +
    find "$VENV_DEST" -name '*.pyc' -delete
fi

# Install launcher wrapper and compatibility symlinks (linuxmix, openface-mixer).
cat > "$PREFIX/bin/linuxface-mixer" <<SH
#!/bin/sh
if [ -x "$VENV_DEST/bin/python3" ]; then
    PY="$VENV_DEST/bin/python3"
elif [ -x "$REPO_ROOT/.venv/bin/python3" ]; then
    PY="$REPO_ROOT/.venv/bin/python3"
else
    PY="python3"
fi
PYTHONPATH="$SHARE\${PYTHONPATH:+:\$PYTHONPATH}" exec "\$PY" -m openface_mixer "\$@"
SH
chmod 755 "$PREFIX/bin/linuxface-mixer"
ln -sfn linuxface-mixer "$PREFIX/bin/linuxmix"
ln -sfn linuxface-mixer "$PREFIX/bin/openface-mixer"

# Desktop entry and hicolor icons (SVG + rendered 48/128/256 PNGs).
fill packaging/linuxface-mixer.desktop "$PREFIX/share/applications/linuxface-mixer.desktop"
rm -f "$PREFIX/share/applications/linuxmix.desktop"

if [ -f openface_mixer/linuxface-mixer.svg ]; then
    icon_src="openface_mixer/linuxface-mixer.svg"
else
    icon_src="openface_mixer/openface-mixer.svg"
fi
install -Dm644 "$icon_src" "$PREFIX/share/icons/hicolor/scalable/apps/linuxface-mixer.svg"
install -Dm644 openface_mixer/openface-mixer.svg "$PREFIX/share/icons/hicolor/scalable/apps/openface-mixer.svg"

ICON_PY=""
if [ -x "$VENV_DEST/bin/python3" ]; then
    ICON_PY="$VENV_DEST/bin/python3"
elif [ -x "$REPO_ROOT/.venv/bin/python3" ]; then
    ICON_PY="$REPO_ROOT/.venv/bin/python3"
elif command -v python3 >/dev/null 2>&1; then
    ICON_PY="python3"
fi
if [ -n "$ICON_PY" ]; then
    QT_QPA_PLATFORM=offscreen "$ICON_PY" - "$icon_src" "$PREFIX/share/icons/hicolor" <<'PY' 2>/dev/null || true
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

# Systemd user units.
fill packaging/openface-mixer-engine.service "$UNIT_DIR/openface-mixer-engine.service"
fill packaging/openface-mixer-engine@.service "$UNIT_DIR/openface-mixer-engine@.service"

# Cinnamon / XDG login autostart entry (launches hidden in system tray).
# Migrate legacy linuxmix.desktop cleanly if present.
if [ -f "$CONFIG/autostart/linuxmix.desktop" ]; then
    if [ -f packaging/linuxface-mixer-autostart.desktop ]; then
        fill packaging/linuxface-mixer-autostart.desktop "$CONFIG/autostart/linuxface-mixer.desktop"
    else
        cp "$CONFIG/autostart/linuxmix.desktop" "$CONFIG/autostart/linuxface-mixer.desktop"
        sed -i \
            -e "s|^Name=.*|Name=LinuxFace Mixer|" \
            -e "s|^Comment=.*|Comment=Start LinuxFace Mixer in the system tray for RME audio interfaces|" \
            -e "s|^Exec=.*|Exec=\"$bindir/linuxface-mixer\" --background|" \
            -e "s|^TryExec=.*|TryExec=$bindir/linuxface-mixer|" \
            -e "s|^Icon=.*|Icon=linuxface-mixer|" \
            "$CONFIG/autostart/linuxface-mixer.desktop"
    fi
    rm -f "$CONFIG/autostart/linuxmix.desktop"
elif [ -f packaging/linuxface-mixer-autostart.desktop ]; then
    fill packaging/linuxface-mixer-autostart.desktop "$CONFIG/autostart/linuxface-mixer.desktop"
fi

# Refresh desktop caches and restart any already-running or enabled user engine units.
gtk-update-icon-cache -q -t "$PREFIX/share/icons/hicolor" 2>/dev/null || true
update-desktop-database "$PREFIX/share/applications" 2>/dev/null || true

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload 2>/dev/null || true
    active_units=$(systemctl --user list-units --plain --no-legend --state=active,activating 'openface-mixer-engine*' 2>/dev/null | awk '{print $1}' || true)
    enabled_units=$(systemctl --user list-unit-files --plain --no-legend --state=enabled 'openface-mixer-engine*' 2>/dev/null | awk '{print $1}' | grep -v '@\.service$' || true)
    restart_units=$(printf '%s\n%s\n' "$active_units" "$enabled_units" | awk 'NF' | sort -u)
    if [ -n "$restart_units" ]; then
        while IFS= read -r unit; do
            [ -n "$unit" ] && systemctl --user restart "$unit" 2>/dev/null || true
        done <<< "$restart_units"
    fi
fi

echo "Installed LinuxFace Mixer locally into $PREFIX."
echo "Launch 'LinuxFace Mixer' from your application menu or run: $PREFIX/bin/linuxface-mixer"
