# Installation

LinuxFace Mixer is a fork of [Openface Mixer](https://github.com/thomas-nelson23/Openface-Mixer)
by Thomas Nelson (MIT license), adding a Qt 6.12 QML GPU console and dedicated desktop
packaging under `linuxface-mixer`.

## Local release install (`make install-local`)

For a local desktop installation into `~/.local` with zero root privileges required (ideal for
the RME Fireface UCX II and other Class Compliant USB interfaces on Ubuntu 24.04, Linux Mint
22.x, Debian, or Arch):

```sh
make install-local
```

This runs `./scripts/install-local.sh`, which:

- Builds `engine/openface-mixer-engine` (automatically falling back to
  `artifacts/build-sysroot/pkgconfig` if system development headers are not installed).
- Installs `openface-mixer-engine` (plus the `linuxface-mixer-engine` and `linuxmix-engine`
  symlinks) and the `linuxface-mixer` launcher (plus the `linuxmix` and `openface-mixer`
  compatibility symlinks) into `~/.local/bin/`.
- Copies the application into `~/.local/share/linuxface-mixer/openface_mixer/` and provisions a
  standalone `~/.local/share/linuxface-mixer/venv/` from `.venv` when available.
- Installs `linuxface-mixer.desktop` into `~/.local/share/applications/` (removing any stale
  `linuxmix.desktop`) and scalable SVG plus 48x48, 128x128, and 256x256 PNG icons into
  `~/.local/share/icons/hicolor/`.
- Migrates any existing `~/.config/autostart/linuxmix.desktop` entry to
  `~/.config/autostart/linuxface-mixer.desktop`.
- Installs the systemd user units into `~/.config/systemd/user/` and restarts any already
  running or enabled `openface-mixer-engine*` user unit.

After every release or local change, re-run `make install-local` to update your installed
**LinuxFace Mixer** desktop application cleanly and non-interactively.

## Debian and Ubuntu `.deb` packages

LinuxFace Mixer provides a dual-mode `.deb` builder in `packaging/deb/build-deb.sh` that writes
packages into `artifacts/packages/`.

### Standard `.deb` (Debian 13+ / Ubuntu 25.04+)

Uses the distribution's native `python3-pyside6.*` packages:

```sh
./packaging/deb/build-deb.sh --mode standard
sudo apt install ./artifacts/packages/linuxface-mixer_*.deb
```

You can also build a standard package via standard Debian tooling (`dpkg-buildpackage -us -uc`)
using the included `debian/` directory.

### Self-contained `.deb` (Ubuntu 24.04 / Linux Mint 22.x)

Ubuntu 24.04 and Linux Mint 22.x do not ship `python3-pyside6.*` in apt. Use
`--mode bundle-pyside6` to package a self-contained relocatable runtime with
`PySide6-Essentials` and `PySide6-Addons` at `/usr/lib/linuxface-mixer/venv`:

```sh
./packaging/deb/build-deb.sh --mode bundle-pyside6
sudo apt install ./artifacts/packages/linuxface-mixer_*+noble_*.deb
```

### Verify a built `.deb`

Run the verification script to check package metadata, `root/root` ownership, absence of
`__pycache__` or stray files, `desktop-file-validate`, `systemd-analyze --user verify`, ELF
hardening flags via `readelf`, and `lintian -i -I`:

```sh
./packaging/deb/verify-deb.sh artifacts/packages/linuxface-mixer_<version>_<arch>.deb
```

## Quick install (script)

On Arch, CachyOS, Debian, Ubuntu, Fedora or openSUSE, run this as yourself (not root):

```sh
curl -fsSL https://raw.githubusercontent.com/kordax/LinuxFace-Mixer/main/scripts/get.sh | bash
```

It downloads the repository to `~/.local/src/LinuxFace-Mixer` (or the checkout an earlier
install came from), installs any missing packages with your package manager, and runs
`make install` there. It asks for your password for the packages and, once, for the udev rules
that let it talk to USB Digiface or FireWire interfaces. Keep that folder: **Updates** in the
settings updates from it. Run the same line again to update or repair an install.
`OPENFACE_DIR=/some/folder` before `bash` puts the checkout somewhere else.

## Requirements

- Linux 6.12 or newer (Digiface USB support in `snd-usb-audio`), or for the Fireface 802, UFX,
  800 or 400 a FireWire port and the `snd-fireface` driver (in the kernel since 5.x), or for the
  USB Firefaces (including the Fireface UCX II) the interface in Class Compliant mode
  (`snd-usb-audio`, any recent kernel), or for the HDSPe cards the `snd-hdspm` driver (in the
  kernel; cards before 2022) or the `snd-hdspe` driver (cards from 2022 on; see
  [hardware notes](HARDWARE.md#selecting-and-using-supported-interfaces)).
- The Digiface USB on its standard firmware, **not** Class Compliant mode. Its Class Compliant
  firmware has no hardware mixer (no TotalMix), so there is nothing for LinuxFace Mixer to
  control; switch back with RME's Firmware Update Tool (Windows or macOS).
- PipeWire with WirePlumber for PipeWire's rate and buffer settings. The hardware mixer works
  without it (under JACK alone, for example).
- Python 3.10+ with PySide6 (including QML/Quick for the Qt 6.12 GPU console).
- libusb 1.0 and udev rules for the Digiface and FireWire access (installed by `make install` or
  the `.deb` package).
- Build tools: a C compiler, `pkg-config`, and the libpipewire development headers.
- `amixer` (alsa-utils) and `pactl` (libpulse).

On Arch / CachyOS:

```sh
sudo pacman -S --needed pyside6 qt6-svg libpipewire libusb alsa-utils libpulse gcc pkgconf make
```

On Debian 13 / Ubuntu 25.04 or newer:

```sh
sudo apt install python3-pyside6.qtwidgets python3-pyside6.qtnetwork python3-pyside6.qtqml python3-pyside6.qtquick python3-pyside6.qtsvg libpipewire-0.3-dev libusb-1.0-0-dev alsa-utils pulseaudio-utils build-essential pkg-config
```

Ubuntu 24.04, Linux Mint 22.x, and Debian 12 have no PySide6 apt packages. Either install the
bundled `.deb` (`--mode bundle-pyside6`), use `make install-local` with a local `.venv`, or
install PySide6 for your user with pip:
`pip install --user --break-system-packages PySide6-Essentials PySide6-Addons`.

On Fedora:

```sh
sudo dnf install python3-pyside6 qt6-qtsvg pipewire-devel libusb1-devel alsa-utils pulseaudio-utils gcc make pkgconf-pkg-config
```

On openSUSE Tumbleweed (PySide6 is named after the Python version, `python313-pyside6` for
Python 3.13):

```sh
sudo zypper install python313-pyside6 pipewire-devel libusb-1_0-devel alsa-utils pulseaudio-utils gcc make pkgconf-pkg-config
```

`make install` installs these by itself where it finds pacman, apt, dnf or zypper.
`OPENFACE_PKG=none make install` skips that, for when you install them some other way.

## Install from source (`make install`)

```sh
git clone https://github.com/kordax/LinuxFace-Mixer.git
cd LinuxFace-Mixer
make install
```

This installs to `~/.local` (or `make install PREFIX=/somewhere/else`), adds **LinuxFace Mixer**
(with `linuxmix` and `openface-mixer` compatibility CLI symlinks) to your app menu, installs
udev rules if needed, and installs the engine's user services. The services are started on
demand by the app and enabled at login once the app has seen the interface, so its mix is
restored at every login. Installing an update restarts the engines that run or are enabled;
after a package upgrade, open each configured device in the app once to enable its service.

Remove it with `make uninstall` (with the same `PREFIX=` if you gave one). The udev rules belong
to root, so it prints the one command that removes them. Mixes and presets stay.

On Arch, [packaging/aur](../packaging/aur) has an upstream recipe for a system package
(`openface-mixer-git`). A packaged copy is updated by the package manager, not by the
**Updates** section.

## Updates

**Updates** in the settings panel shows which version is installed. A few seconds after the app
starts it looks on GitHub for a newer one, without a word unless there is one: then the gear
button gets a dot and the section lists what is new. Untick *Check when the app starts* to look
only when you press **Check for updates**.

*Update to* chooses what you get:

- **Releases** (the default): versions that have been tried, tagged `vX.Y.Z` on `main`. A
  copy that is already past the newest release stays as it is until the next one. Until the
  first release is tagged, this follows `main`.
- **Latest changes**: every change as soon as it is merged into `main`. For testers.
- **Development preview**: the `dev` branch, where contributors' work is tried out before it
  comes to `main`. Work in progress: things may change or break. (It was called *Desktop Audio
  preview*, on the `desktop-audio` branch; a copy that followed it moves to `dev` by itself.)

**Update and restart** backs up `~/.config/openface-mixer` (the newest three backups are
kept), fast-forwards the checkout you installed from, reinstalls and restarts. Choosing a
preview, or going back from one to Releases or Latest changes, shows **Switch and restart**,
which switches that checkout to the other branch the same way. Keep the checkout where it is
and on `main` or the preview's branch; if it has local changes or commits of its own, update
by hand with `git pull && make install`.

What changed in each version is in [CHANGELOG.md](../CHANGELOG.md), with a list of fixes that
still need a tester with the hardware.
