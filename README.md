# LinuxFace Mixer

A GPU-accelerated, TotalMix-style hardware DSP mixer, routing matrix, and control panel for **RME audio interfaces** on Linux.

> **Upstream attribution:** LinuxFace Mixer is a fork of **[Openface Mixer](https://github.com/thomas-nelson23/Openface-Mixer)** by Thomas Nelson (MIT License). It builds directly on Openface Mixer's hardware DSP engine, PipeWire Desktop Audio routing, and RME device protocol support while introducing a native Qt 6.12 QML + `QCanvasPainter` RHI interface, seven switchable studio console designs, a real-time system tray Mini-Mixer, a GPU DigiCheck-style signal analyzer, and dual Debian/Ubuntu `.deb` packaging.

![LinuxFace Mixer: Obsidian Vector console view](docs/screenshots/01-obsidian-vector.png)

## What LinuxFace Mixer Adds Over Upstream

- **GPU-accelerated Qt 6.12 QML + `QCanvasPainter` UI:** smooth 60 fps hardware peak/RMS metering, EQ/Dynamics/Room EQ curves, rotary dials, and analog VU meters rendered via Qt RHI with native dark `Qt.labs.StyleKit` theming.
- **7 distinct switchable studio designs:** switch complete console layouts (not just color palettes) in Settings while keeping full unified hardware and DSP parity across every theme.
- **System tray Mini-Mixer:** click the tray icon for instant Main Out, Phones, Dim/Mono/Talkback, live input activity meters, and 1-8 snapshot recall, with automatic start-in-tray support.
- **Built-in GPU Signal Analyzer:** multi-channel Peak/RMS meter bridge, stereo scope, and correlation readout inspired by RME DigiCheck.
- **Fireface UCX II refinements:** 4096-event SHM v19 hardware readback ring buffer, stereo-pair DSP/hardware synchronization, non-destructive first-launch `hw_edited` protection, and HiDPI UI scaling from 50% to 150%.
- **Debian and Ubuntu packaging:** reproducible `.deb` builds for Debian 13+/Ubuntu 25.04+ and self-contained bundled-PySide6 `.deb` builds for Ubuntu 24.04 (Noble) / Linux Mint 22.

## Supported RME Interfaces

LinuxFace Mixer drives the interface's own internal DSP mixer directly (zero added monitoring latency, mix continues running even when the GUI is closed):

- **USB (Class Compliant mode):** RME Fireface UCX II, Fireface 802, UFX, UFX II, UFX III, UFX+, and RME Digiface USB
- **FireWire:** RME Fireface 802, UFX, 800, and 400
- **PCIe (HDSPe):** RME HDSPe RayDAT, AIO, AIO Pro, and AES

See [docs/HARDWARE.md](docs/HARDWARE.md) for device-specific controls, effects, and notes.

## Screenshots

### 7 Switchable Studio Console Designs

| Obsidian Vector (Default) | RME UCX II Half-Rack Faceplate |
| :---: | :---: |
| ![Obsidian Vector](docs/screenshots/01-obsidian-vector.png) | ![UCX II Faceplate](docs/screenshots/02-ucx2-faceplate.png) |

| Copper Analog Hybrid | Cacao Espresso & Honey Gold |
| :---: | :---: |
| ![Copper Analog Hybrid](docs/screenshots/03-copper-analog.png) | ![Cacao Espresso](docs/screenshots/04-cacao-espresso.png) |

| Horizontal Blade Rack | Switchpoint Ghost Rail |
| :---: | :---: |
| ![Horizontal Blade Rack](docs/screenshots/05-horizontal-blade.png) | ![Switchpoint Ghost Rail](docs/screenshots/06-switchpoint-ghost.png) |

| Focus Strip + Deep DSP Inspector | System Tray Mini-Mixer |
| :---: | :---: |
| ![Focus Inspector](docs/screenshots/07-focus-inspector.png) | ![Tray Mini-Mixer](docs/screenshots/08-mini-mixer.png) |

### Signal Analyzer, Routing Matrix and Settings

| GPU DigiCheck Signal Analyzer | Routing Matrix |
| :---: | :---: |
| ![Signal Analyzer](docs/screenshots/09-analyzer.png) | ![Routing Matrix](docs/screenshots/10-matrix.png) |

![Settings and PipeWire Desktop Audio](docs/screenshots/11-settings-desktop.png)

## Key Features

- **Hardware DSP mixing & submixes:** Hardware Inputs, Software Playback, and Hardware Outputs with TotalMix-style submix selection, Trim, Cue, Mirror Submix, Fader/Mute/Solo groups, and 8 snapshot slots.
- **Full channel & global DSP:** preamp gain, 48V phantom power, Hi-Z instrument mode, AutoSet, reference levels, 3-band EQ + Low Cut, Dynamics + AutoLevel, 9-band Room EQ (with per-channel delay and volume calibration), Reverb, and Echo where supported by hardware.
- **Control Room:** Main Out, Speaker B, Phones, Dim, Mono, Talkback, External In, and Recall level.
- **PipeWire Desktop Audio:** create virtual desktop playback sinks (Mono up to 7.1/Cube) and recording sources directly in **Settings -> Desktop Audio**, routed cleanly to hardware channels.
- **Remote control:** bidirectional OSC, RME ARC USB, and Mackie Control MIDI support.
- **Non-destructive config migration:** existing mixes in `~/.config/openface-mixer` and `~/.config/linuxmix` are preserved automatically.

## Installation

### Local install from source (recommended for testing)

```sh
git clone https://github.com/kordax/LinuxFace-Mixer.git
cd LinuxFace-Mixer
make install-local
```

Launch **LinuxFace Mixer** from your application menu or run `linuxface-mixer` (legacy aliases `linuxmix` and `openface-mixer` are also provided).

### Build Debian / Ubuntu `.deb` packages

```sh
# Debian 13+ / Ubuntu 25.04+ (uses system PySide6 packages)
make deb

# Ubuntu 24.04 (Noble) / Linux Mint 22 (self-contained bundled PySide6 6.12)
make deb-noble
```

Built packages are written to `artifacts/packages/`. For full distro dependencies, udev rules, systemd user service setup, and uninstall instructions, see [docs/INSTALL.md](docs/INSTALL.md).

## Keyboard Shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+,` | Open or close Settings |
| `Ctrl+1` / `Ctrl+2` / `Ctrl+3` / `Ctrl+4` | Switch between Mixer, Routing Matrix, Room EQ, and Signal Analyzer |
| `Ctrl+=` / `Ctrl+-` / `Ctrl+0` | Step UI scale up / down / reset to 100% |
| `Shift+Drag` / `Shift+Scroll` | Fine fader, pan, and rotary dial adjustment |
| `Double-click` / `Alt+Click` | Reset fader or pan to default (Phones safely resets to `-12.0 dB`) |
| `Esc` | Close active popup, drawer, overlay, or Settings |
| `Ctrl+Q` | Quit LinuxFace Mixer |

## Architecture & Documentation

- [docs/INSTALL.md](docs/INSTALL.md): Dependencies, installation, `.deb` packaging, and uninstall steps
- [docs/HARDWARE.md](docs/HARDWARE.md): Supported RME interfaces, hardware DSP details, and CC-mode notes
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): C engine, shared memory protocol, and PipeWire integration

## Credits & License

LinuxFace Mixer is released under the **MIT License** (see [LICENSE](LICENSE)).

Original project: **[Openface Mixer](https://github.com/thomas-nelson23/Openface-Mixer)** by Thomas Nelson.
