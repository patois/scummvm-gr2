# ScummVM installer for GR-2

## Unofficial software — not supported by Tasty Chips

This software is an independent community project. It is not affiliated with,
endorsed by, or supported by Tasty Chips. For installation help, bug reports,
and support, please contact this project’s maintainers rather than Tasty Chips.
Use it at your own risk.

## ScummVM on the GR-2 display

Select **Add Game** to browse for a game you own. Open **Global Options** to adjust the display, or press **FIL** to bring up the virtual keyboard. These screenshots show the ARM64 release at 1024 × 600 with an empty library.

[![ScummVM launcher with Add Game highlighted beside an empty library](docs/screenshots/library.png)](docs/screenshots/library.png)

| Adjust graphics settings | Enter text with the virtual keyboard |
| --- | --- |
| [![Global Options showing graphics mode, aspect ratio and fullscreen settings](docs/screenshots/graphics.png)](docs/screenshots/graphics.png) | [![Virtual keyboard open over the ScummVM launcher](docs/screenshots/keyboard.png)](docs/screenshots/keyboard.png) |

## Installing a release

Download the ARM64 runtime `scummvm-gr2.tar.gz`, its `.sha256` sidecar and
`scummvm-gr2-source.tar.gz` for the installer. Verify checksums and extract
the source archive. Keep the runtime and its sidecar together. Follow the
installation instructions below from the extracted source directory.
The Debian sources and notices are a separate download for rebuilds.

## Host requirements for building

- A dedicated Debian 12 (Bookworm) Linux ARM64/aarch64 build environment,
  separate from the GR-2, with Bash, Python 3 (Debian 12 supplies 3.11)
  and root/sudo access for builder preparation.

- A writable checkout and space for downloaded inputs, dependency caches,
  compiled objects and output bundles. Initial preparation/downloads need
  network access to the configured Debian snapshot and upstream sources.

- C/C++ compiler, Make, dpkg-dev, pkg-config, Python 3 and CA certificates;
  SDL2 plus the ScummVM build dependencies installed by apt-get build-dep.
  The preparation scripts enable Debian source repositories; the default build
  uses the selected Debian ScummVM source package. Games are not required to
  build. OpenSSH, expect and the deployment tar options below are required only
  when using the remote installation helpers.

- Run sudo bash prepare-build.sh only in that dedicated builder. It configures
  the builder's APT sources and installs the dependencies; do not run it on the
  instrument. tools/install-build-deps.sh contains the package list.

- Optional container build: Docker able to run linux/arm64 containers, either
  on an ARM64 host or with ARM64 emulation configured on another architecture.
  Build the local image using this project's Docker recipe; native scripts are
  the primary workflow. See BUILDING.md for commands and input selection.

Standalone installer for running ScummVM on the GR-2 without changing its firmware,
boot configuration or existing overlay filesystem.

**Status:** the owner confirmed installation, startup, touchscreen, panel input,
Master/Phones and return gestures on the physical GR-2. Hardware findings
come from earlier GR-2 hardware inspection; their reuse does not establish
that ScummVM's display, audio or touchscreen already work.

The launcher supports a USB mouse/keyboard or gamepad. New builds also include
touchscreen mouse input, configurable panel mouse/keyboard controls, and physical
Master/Phones volume controls. See [input setup and mapping](docs/INPUT.md).

## Build a runtime

### Debian ARM64 build machine

Use a separate **Debian 12 ARM64 build machine**, not the instrument. Copy this repository
onto the build machine and run:

```sh
sudo bash build-bundle.sh /tmp/scummvm-gr2.tar.gz --install-build-deps
```

This installs Debian's ScummVM build dependencies **in the builder only**, downloads
the corresponding Debian source package and compiles it with `--enable-vkeybd`.
It collects the built executable/data, keyboard packs, dependent libraries and
copyright notices, verifies compiled `VirtualKeyboard` support and both valid
layout packs, and checks SDL2's KMSDRM backend. It produces an archive plus a
`.sha256` sidecar. This baseline uses Debian 12's source version, not necessarily
the latest ScummVM release. Source/package versions and build configuration are
recorded in the bundle. Build sources/objects are kept under
`/var/cache/scummvm-gr2/` inside the Debian builder for subsequent builds there;
subsequent runs reuse that source cache.
Optional game engines, soundfonts and separately loaded assets need checking against
the games you intend to run. No game files are included.

Copy both output files back to the Mac. Runtime downloads/build output stay outside
this source repository. Native target libc, GPU drivers, ALSA configuration and
kernel remain in use; the target must match the Debian 12 ARM64 baseline.

## Install and run

Deployment host requirements: Bash, Python 3, OpenSSH, `expect`, and `tar` with `--no-xattrs`
(supported by macOS's bundled tar).
Target requirements include Python 3, systemd, util-linux (`flock` and `findmnt`), the existing
native graphics/audio stack and a writable executable installation directory.

The default installation is **`/media/internal/apps/scummvm`**, on the GR-2's
persistent internal data partition. Games, saves, settings, cache and logs default
to **`/media/internal/apps/scummvm/userdata`**:

```sh
./remote-install.sh 10.55.0.1 22 \
  --bundle /path/to/scummvm-gr2.tar.gz
./remote-start.sh 10.55.0.1 22
```

The installer requires `/media/internal` to be a mounted, writable disk filesystem
and to allow execution for the runtime. It refuses to fall back into the RAM-backed
root overlay when internal storage is unavailable. No mounts or overlay settings
are changed. Use `--prefix` and `--data-dir` to choose other dedicated locations.

The installer checks archive hashes and file manifests, refreshes the deployment
scripts, touch/panel/volume modules and defaults from this checkout, seals a fresh
manifest, and checks runtime compatibility. The ScummVM binary, libraries and game
engine data are reused from the verified bundle. Refresh provenance is recorded in
`source-refresh.json`. Thus a compatible keyboard-enabled bundle can be reused
without a build machine rebuild when only installer/input/volume code changes. Legacy
bundles without compiled keyboard support must be rebuilt; adding scripts or
layout files alone cannot enable the keyboard. Existing user settings are
preserved; fresh installations receive current defaults. The installer
installs releases under `/media/internal/apps/scummvm/releases/`, and preserves existing ScummVM
configuration and saves. It does not start the application during installation.
Stop ScummVM before updating. An existing data path is retained on reinstall;
changing it requires an explicit migration rather than silently abandoning saves.

Installed application files, release directories and userdata are owned by `gr2`
and its primary group. Reinstalling or applying an input update also corrects
ownership of existing installed files. Ownership changes stay within the
installation/data trees and do not follow symlinks into other directories. The
`gr2` account must already exist. Installation and hardware/service helpers still
require root; files created later by a running root process can be root-owned.

Build the keyboard-enabled runtime once, then reuse it for later installer/input
updates. For a fresh reinstall from the older temporary `/opt/scummvm-gr2` location:

```sh
sudo bash build-bundle.sh /tmp/scummvm-gr2-keyboard.tar.gz --install-build-deps
bash remote-start.sh 10.55.0.1 22 --prefix /opt/scummvm-gr2 --stop
bash remote-install.sh 10.55.0.1 22 \
  --bundle "$HOME/Downloads/scummvm-gr2-keyboard.tar.gz"
bash remote-start.sh 10.55.0.1 22
```

The existing temporary installation and game folders under `/tmp` are not migrated.
Put games you want to retain in the new `userdata/games/` directory, then add them
in ScummVM. Copy any old saves/settings manually if you want to retain them.

Stop other applications using the display, audio or panel through their own
launchers before starting ScummVM. ScummVM startup records and stops the original GR-2
services; stopping or exiting ScummVM restores those previously active services.
The startup check establishes that the service stays active, not that physical
screen/audio validation has passed.

Use ScummVM's **Add Game** dialog to select your own game directories under the
chosen data directory's `games/` folder. ScummVM's GUI handles input/keymap settings.

All remote scripts default to `10.55.0.1:22` and ask for confirmation before
connecting, showing the device, installation path and intended action. Press
Enter or answer `n` to cancel. Use `--yes` (or `-y`) to skip this prompt in scripts;
without an answer, noninteractive runs cancel. Override the destination with
`--host HOST --port PORT`. The existing positional `IP PORT` arguments remain
supported by `remote-install.sh`, `remote-start.sh` and `remote-update-input.sh`.

```sh
./remote-start.sh                         # Confirm and start on 10.55.0.1:22
./remote-start.sh --stop --yes             # Stop without prompting
./remote-start.sh --host other-gr2 --port 2222
./remote-install.sh --bundle "$HOME/Downloads/scummvm-gr2-keyboard.tar.gz"
./remote-update-input.sh
```

Transfer an archived game from your Mac with:

```sh
./install-game.sh "$HOME/Downloads/My Game.zip"
# Override the suggested archive-derived subdirectory:
./install-game.sh "$HOME/Downloads/My Game.zip" --name my-game
# Other connection or installation paths:
./install-game.sh game.tar.gz --host 10.55.0.1 --port 22 \
  --prefix /media/internal/apps/scummvm
```

The script checks the installation marker and its recorded `data-dir`, and requires
the existing `games/` directory to be writable before uploading any files. It
prints the suggested subdirectory and uses it unless `--name` is given. Existing
destinations are refused. Files are installed as `gr2`; `--user`, `--identity`
and `--known-hosts` use the same SSH options as the other host scripts.

ZIP and tar archives (including gzip, bzip2 and xz compression) are unpacked and
validated locally. A single enclosing directory chain is removed; multi-folder
game layouts are preserved. Links, special files, duplicate paths and traversal
paths are rejected. Local extraction catches archive problems before transfer,
keeps decompression off the instrument and needs temporary space on your Mac.
The validated files are recompressed for transfer, then extracted into a temporary
directory on the games disk and published after success. Both the compressed
upload and extracted game need room on that disk; uploads avoid RAM-backed `/tmp`.
The script cleans up its temporary directories on normal success or failure.
RAR/7z and installer executables are not supported; extract those locally first
and create a ZIP or tar archive of the game data.

After transfer, use **Add Game** in ScummVM and select the printed directory (or
its game-data subdirectory). The script copies files without editing ScummVM's
game list or restarting it.

The baseline launcher enables the first joystick and requests fullscreen stereo
48 kHz audio through the onboard card. It keeps settings local to this application.

To add the new input support to an existing installation, save your game, then run:

```sh
bash remote-start.sh 10.55.0.1 22 --stop
bash remote-update-input.sh 10.55.0.1 22
bash remote-start.sh 10.55.0.1 22
```

This reuses the installed runtime without rebuilding the build machine bundle. Touch maps to
pointer movement and left-click dragging. OP moves the pointer horizontally,
TOP1 vertically, OP push left-clicks, and REC right-clicks. Hold SHIFT for finer
movement. SETTINGS opens the global menu with Ctrl+F5, PRESET sends Escape, and PLAY sends Enter. Hold
PLAY+PRESET for three seconds to exit. Full mapping, calibration and recovery
instructions are in [input setup](docs/INPUT.md).

**FIL opens the on-screen keyboard** (Ctrl+F7) with the keyboard-enabled runtime.
Tap its keys to type into games. The installer/runtime check rejects binaries
without compiled virtual-keyboard support or missing/corrupt layout packs.

Save your game before stopping:

```sh
./remote-start.sh 10.55.0.1 22 --stop
```

SSH can disconnect after startup; it is not the lifetime owner of the application.
This baseline does not provide automatic USB-stick launch or a boot-time service.

## Credentials and paths

Device defaults are `gr2` / `gr-2`. Override the password through
`SCUMMVM_GR2_PASSWORD`, or use `--identity /path/to/key`. Host keys are recorded
separately under `~/.cache/scummvm-gr2/known_hosts`; `--known-hosts` overrides it.
Other users and prefixes are supported through `--user` and `--prefix`.
Use dedicated absolute remote paths without spaces or dot components.

Data directories under `/media/internal/apps/scummvm/userdata`:

- `config/scummvm.ini`: preserved user configuration.
- `config/input.json`: preserved touchscreen transform and panel mapping.
- `cache/volume-state.json`: live knob readings and applied volume levels.
- `games/`: games supplied by you.
- `saves/`: save games.
- `cache/`: application cache.
- `logs/session.log`: stdout/stderr from the managed application.

## Development and handoff

- [GR-2 platform findings](docs/GR2_PLATFORM_NOTES.md)
- [Architecture and next milestones](docs/DEVELOPMENT.md)
- [Provenance](docs/PROVENANCE.md)
- [Validation status](docs/VALIDATION.md)

```sh
python3 -m unittest discover -s tests -v
```

ScummVM flags and SDL behavior are based on the official
[command-line documentation](https://docs.scummvm.org/en/latest/advanced_topics/command_line.html)
and [SDL2 documentation](https://wiki.libsdl.org/SDL2/README-linux).

## Source distribution and required inputs

This repository contains conversion source and build/install tools, without
ScummVM binaries, runtime libraries or games. On a separate Debian 12 ARM64
build machine, run `sudo bash build-bundle.sh /tmp/scummvm-gr2.tar.gz --install-build-deps`.
The script obtains Debian build dependencies and the matching ScummVM source
package, builds it with virtual keyboard support and verifies a local bundle.
It records the selected source/package versions in that bundle. The text
installer scripts deploy your locally generated output; binary installer
bundles are not part of this source distribution.

You must supply your own game files. Use `install-game.sh` with a local game
archive; no games, saves or downloaded runtime artifacts belong in Git.

Build environments, source selection, upstream updates and redistribution:
see BUILDING.md. Canonical project name: scummvm-gr2.

## Optional GR-2 Launcher integration

Copy `tools/scummvm_manifest.py` to the installed ScummVM app directory.
On the instrument, run the following command from that directory.

```sh
python3 scummvm_manifest.py .
```

Review the printed JSON and save it as `gr2-app.json` in the same directory.
Preserve any custom manifest. The helper reads `data-dir`, checks for
`current/bin/scummvm` and leaves the installation unchanged. The launcher
runs ScummVM directly and owns panel input. Choose games inside ScummVM.
The standalone installer and startup scripts remain independent.

The helper comes from GR-2 Launcher revision `dad1beb`. Its
[Careware license](docs/launcher-helper-license.txt) applies to the helper
only in this repository.
