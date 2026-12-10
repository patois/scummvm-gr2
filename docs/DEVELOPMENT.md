# Architecture and next work

## Current source layout

- `build-bundle.sh`: compile Debian12 ARM64 ScummVM with `--enable-vkeybd` in a
  separate build build machine, install its data/keyboard packs and collect a runtime bundle.

- `Dockerfile` and `build-container.sh`: pinned Debian12 ARM64 build environment
  and invocation of `build.sh` / `build-bundle.sh`. See BUILDING.md for source
  selection and upstream version updates.
- `tools/collect-libs.py`: gather dependency closure, retaining native libc/GPU.
- `tools/bundle.py`: manifest identity, hash verification, guarded extraction.
  Host installation refreshes deployment/input/volume sources in the extracted
  payload and reseals it, allowing old compatible runtime bundles to be reused.
- `remote-install.sh`, `remote-start.sh`, `host/`: Mac-side SSH transport.
- `install-game.sh`, `tools/game_archive.py`: local ZIP/tar validation and game
  upload into the installed data directory, with staged publication and no
  overwrite of existing games. No runtime rebuild is needed for this host tool.
- `target/install.sh`: versioned releases and preserved user data/config.
  Installation/reinstallation assigns the application and data trees to `gr2`
  and its primary group, without following symlinks into other trees.
- `target/launch-scummvm.sh`: application-local SDL/ALSA settings and paths.
- `target/start-gr2.sh`, `restore-gr2.sh`: transient service and vendor restoration.
- `target/input-session.py`: session-owned touch/panel mouse and keyboard adapter.
- `target/gr2_volume.py`: session-owned ADC/mixer controls and application-local
  ALSA softvol configuration; no ScummVM binary patch is required.
- `remote-update-input.sh`, `target/update-input.sh`: add input support to an
  installed runtime as a fresh manifested release, without a new build machine build.
- `config/input.json`: default editable input mapping and touch transform.
- `hardware/`: hardware-access classes and known board mapping. PanelSPI, PanelADC
  and PhonesMixer are owned by the session adapter after the shared guard passes.

The ScummVM source is unchanged; Debian's configure rules add `--enable-vkeybd`.
System Python3 is used for packaging,
checks and input translation, not for rendering or audio processing.

## Milestones

1. Build on a dedicated Debian12 ARM64 build machine; retain archive and checksum outside
   Git. Run runtime-check against its private libraries. Inspect the package's
   optional dynamically loaded engines/assets before adding extra game support.
2. Install to `/media/internal/apps/scummvm`, with persistent data under `userdata/`.
   Stop other applications through their own launchers first. Verify launcher
   screen, pointer, fullscreen scaling/rotation and audible output with a USB
   mouse/keyboard or gamepad. Test a legally available small demo/game separately.
3. Test save/load and data retention, then normal exit, stop, startup failure and
   restoration of the original instrument. An active service alone is insufficient.
4. Physically validate the implemented panel-to-keyboard/mouse adapter and held
   recovery combination. See docs/INPUT.md for the default mapping and checks.
5. Physically validate the application-local ALSA gain stage and independent
   Phones hardware control, including audible response and saved-state restoration.
6. Inspect existing touchscreen input read-only, then validate the implemented
   touch-to-mouse bridge, rotation and dragging. Kernel/firmware changes remain
   out of scope.
7. Optional USB-stick deployment and launch flow, preserving current overlay shape.

## Future improvements

Roadmap recorded 2026-12-07. These are proposals, not claims of device support.
See [INPUT.md](INPUT.md) for implemented mappings and [VALIDATION.md](VALIDATION.md)
for the distinction between local tests, user reports and hardware verification.

### Validate the current controls first

Double-tap position tolerance and two/three-finger right/middle taps are already
implemented and locally tested, but have not been deployed or physically validated.
Check three-contact detection, accidental left-click prevention, double-tapping,
small targets, single-finger dragging and cancellation during finger movement on
the actual GR-2. Tune the 120 ms gesture window and 24-pixel double-tap radius
from attended use. Confirm that existing input settings survive an update.

Also complete the existing save/load, persistent storage, audible volume and
vendor-service restoration checks before treating the installation as fully
validated. Local tests and a running service do not establish these results.

### Extend control coverage

Most point-and-click controls are covered by the current mapping. Broader game
coverage needs convenient access to additional actions; no single mapping can
guarantee that every ScummVM game is comfortable to play on the panel.

| Priority | Improvement | Proposed behavior and constraints |
| --- | --- | --- |
| High | Secondary panel-button layer | Access extra actions while retaining the current primary mappings. Choose a modifier after testing button reach; physical SHIFT currently provides fine pointer movement. Layer changes must release the correct held keys and preserve the recovery combination. |
| High | Pause/resume | Provide a dedicated or layered binding to the game's pause action. Extend the adapter's accepted key names if a required key such as Pause is missing. Verify the binding per engine. |
| High | Game-specific action bindings | Offer inventory, examine, interact, skip dialogue and character switching where supported. Start with ScummVM's per-game Keymaps rather than assuming universal shortcuts. |
| Medium | Original game menu | Provide an optional F5 binding where appropriate, alongside SETTINGS/Ctrl+F5 for ScummVM's global menu. The two menus serve different purposes and bindings vary by game. |
| Medium | Held middle mouse button | Add a physical or layered middle-button mapping for holding and dragging. The three-finger gesture currently produces a tap only; REC already supports held right-click. |
| Medium | Keyboard modifiers | Provide actual held Shift/Ctrl/Alt for games that require them. Physical SHIFT currently sends no keyboard Shift event. Test modifier ownership alongside existing shortcuts and pointer fine movement. |
| Medium | Numeric keypad and diagonal movement | Extend accepted key names and provide optional mappings for games with keypad movement or combat. Check simultaneous direction/action presses; evaluate a USB gamepad for movement-heavy games. |
| Later | Save/load conveniences | Add optional shortcuts only where the engine supports them. SETTINGS already provides access to the global menu; confirm save/load availability per game before defining quick-save/load bindings. |

ScummVM 2.7.0 documents global and per-game action assignment in
[Keymaps](https://docs.scummvm.org/en/v2.7.0/settings/keymaps.html), including
pause, game menu and skip actions. Its
[keyboard shortcuts](https://docs.scummvm.org/en/v2.7.0/use_scummvm/keyboard_shortcuts.html)
document Ctrl+F5 for the global menu and Ctrl+F7 for the virtual keyboard.
Use the running engine's available actions when choosing bindings.

### Make controls easier to configure and verify

- Add a readable control reference for the active primary/secondary mappings,
  and consider an application-local editor for gesture timing and panel mappings.
  Preserve user customizations and provide a way to restore defaults.
- Check the virtual keyboard's text entry, punctuation, modifiers and function
  keys in representative games. Provide physical bindings for actions that must
  remain held while playing; text entry alone does not cover those interactions.
- Record a small game compatibility matrix with tested runtime version, engine,
  required bindings, text entry, save/load and exit/restoration results. Keep game
  data, personal saves and diagnostic logs outside Git.

Implement additions in the existing session-owned input adapter, retaining one
panel/ADC reader and its cleanup path. Build any required runtime changes only in
the separate Debian 12 ARM64 build machine. Validate new control behavior locally, then on
the GR-2 with an attended game; record those results separately.

## Test commands

```sh
python3 -m unittest discover -s tests -v
bash -n build-bundle.sh install-game.sh remote-*.sh host/*.sh target/*.sh
```

Always state which checks ran locally, in the builder and on actual hardware.
The input adapter owns panel access within the ScummVM session. It does not
install a separate panel service. It owns volume knobs within that same session. Local input tests
do not establish device calibration or physical button/encoder operation.
