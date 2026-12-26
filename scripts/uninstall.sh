#!/usr/bin/env bash
# Remove what scripts/install.sh or scripts/install-local.sh put in ~/.local (or PREFIX)
# and the login entries the app made. Your saved mixes in ~/.config/openface-mixer are kept.
set -u
PREFIX="${PREFIX:-$HOME/.local}"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}"
UNIT_DIR="$CONFIG/systemd/user"

systemctl --user disable --now openface-mixer-engine.service 2>/dev/null
for unit in $(systemctl --user list-units --all --plain --no-legend 'openface-mixer-engine@*' | awk '{print $1}'); do
    systemctl --user disable --now "$unit" 2>/dev/null
done

# Stop engines started without systemd by matching /proc/<pid>/exe and cmdline[0].
my_uid="$(id -u)"
for pid in /proc/[0-9]*; do
    pid="${pid#/proc/}"
    [ -r "/proc/$pid/status" ] || continue
    awk -v u="$my_uid" '$1 == "Uid:" { exit ($2 == u ? 0 : 1) }' "/proc/$pid/status" 2>/dev/null || continue
    exe=$(readlink "/proc/$pid/exe" 2>/dev/null || true)
    exe="${exe% (deleted)}"
    base=$(basename "$exe" 2>/dev/null || true)
    if [ "$base" != "openface-mixer-engine" ] && \
       [ "$base" != "linuxface-mixer-engine" ] && \
       [ "$base" != "linuxmix-engine" ]; then
        cmd0=$(tr '\0' '\n' < "/proc/$pid/cmdline" 2>/dev/null | head -n 1 || true)
        base=$(basename "$cmd0" 2>/dev/null || true)
    fi
    if [ "$base" = "openface-mixer-engine" ] || \
       [ "$base" = "linuxface-mixer-engine" ] || \
       [ "$base" = "linuxmix-engine" ]; then
        kill -TERM "$pid" 2>/dev/null || true
    fi
done

rm -f "$PREFIX/bin/linuxface-mixer" "$PREFIX/bin/linuxmix" "$PREFIX/bin/openface-mixer" \
      "$PREFIX/bin/openface-mixer-engine" "$PREFIX/bin/linuxface-mixer-engine" "$PREFIX/bin/linuxmix-engine" \
      "$PREFIX/share/applications/linuxface-mixer.desktop" \
      "$PREFIX/share/applications/linuxmix.desktop" \
      "$PREFIX/share/applications/openface-mixer.desktop" \
      "$PREFIX/share/icons/hicolor/scalable/apps/linuxface-mixer.svg" \
      "$PREFIX/share/icons/hicolor/scalable/apps/linuxmix.svg" \
      "$PREFIX/share/icons/hicolor/scalable/apps/openface-mixer.svg" \
      "$PREFIX/share/icons/hicolor/48x48/apps/linuxface-mixer.png" \
      "$PREFIX/share/icons/hicolor/128x128/apps/linuxface-mixer.png" \
      "$PREFIX/share/icons/hicolor/256x256/apps/linuxface-mixer.png" \
      "$PREFIX/share/icons/hicolor/48x48/apps/linuxmix.png" \
      "$PREFIX/share/icons/hicolor/128x128/apps/linuxmix.png" \
      "$PREFIX/share/icons/hicolor/256x256/apps/linuxmix.png" \
      "$UNIT_DIR/openface-mixer-engine.service" "$UNIT_DIR/openface-mixer-engine@.service" \
      "$UNIT_DIR"/pipewire.service.wants/openface-mixer-engine*.service \
      "$UNIT_DIR"/default.target.wants/openface-mixer-engine*.service \
      "$CONFIG/autostart/linuxface-mixer.desktop" \
      "$CONFIG/autostart/linuxmix.desktop" \
      "$CONFIG"/autostart/openface-mixer-*.desktop \
      /dev/shm/openface-mixer-*"$(id -u)"
rm -rf "$PREFIX/share/linuxface-mixer" "$PREFIX/share/linuxmix" "$PREFIX/share/openface-mixer"
systemctl --user daemon-reload
gtk-update-icon-cache -q -t "$PREFIX/share/icons/hicolor" 2>/dev/null || true
update-desktop-database "$PREFIX/share/applications" 2>/dev/null || true
echo "Removed LinuxFace Mixer. Saved mixes and presets are still in $CONFIG/openface-mixer (delete it if you like)."

# The udev rules belong to root.
rules=()
for rule in /etc/udev/rules.d/70-rme-digiface.rules /etc/udev/rules.d/70-rme-fireface.rules; do
    [ -e "$rule" ] && rules+=("$rule")
done
if ((${#rules[@]})); then
    if [ -w /etc/udev/rules.d ]; then
        rm -f "${rules[@]}"
    else
        echo "The udev rules that give you access to the interfaces are still installed. To remove them, run:"
        echo "  sudo rm ${rules[*]}"
    fi
fi
