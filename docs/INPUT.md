# Touchscreen and panel input

Input support is implemented in `target/input-session.py`, using the kernel's
existing evdev touchscreen and two session-owned uinput devices: an absolute
mouse and a keyboard. It uses Python's standard library and does not install
packages or change firmware, boot settings, global input rules or ALSA configuration.
The session also reads the physical Master and Phones knobs through the same
hardware owner. ADC channels for the fader and CV are sampled but ignored.

The user has reported successful installation/startup of the earlier runtime.
The new input adapter has local automated tests. Read-only device inspection
confirmed the Goodix touchscreen, type-B support and raw axis ranges; orientation,
pixel alignment, panel directions and game behavior need attended validation.

## Update an installed runtime

Save your game first. From this checkout on the Mac:

```sh
bash remote-start.sh 10.55.0.1 22 --stop
bash remote-update-input.sh 10.55.0.1 22
bash remote-start.sh 10.55.0.1 22
```

The update refuses while ScummVM is active. It verifies the current release,
shares its unchanged immutable runtime files into a new release using hard links,
adds input support, seals a fresh manifest,
and uses the existing installer. Existing releases, game files, saves and settings
are preserved. Replaced files are unlinked first, so the original release is not
modified. This avoids duplicating unchanged runtime files on storage, including
RAM when an older installation uses the root overlay.
No build machine build is required. New build machine builds include this support too.
The transport supports the same `--prefix`, `--user`, `--identity` and
`--known-hosts` options as the other remote scripts.

## Default mapping

| Control | Action |
| --- | --- |
| One-finger tap | Left-click on release |
| One finger held or moved | Left-button hold/drag; releases when the finger lifts |
| Two-finger tap | Right-click at the first finger's position |
| Three-finger tap | Middle-click at the first finger's position |
| OP encoder | Pointer X; sign -1 corrects the observed reversed direction |
| TOP1 encoder | Pointer Y; sign -1 corrects the observed reversed direction |
| TOP2 encoder | Mouse wheel |
| OP push | Left mouse button; hold to drag |
| REC | Right mouse button |
| SHIFT held | Fine pointer movement: 2 instead of 12 pixels per encoder step |
| SETTINGS | Ctrl+F5 (ScummVM global menu) |
| PRESET | Escape |
| PLAY | Enter |
| PEQ / MAC | Up / Down arrow |
| EFX / MOD | Left / Right arrow |
| MIX | Space |
| ENV | Tab |
| WIN | Backspace |
| FIL | Ctrl+F7 (ScummVM on-screen keyboard) |
| PLAY + PRESET held for 3 seconds | Stop ScummVM and restore the recorded vendor services |

Buttons send held key/button states, not repeated click pulses. Buttons held
when the adapter starts are ignored until released. The recovery combination also
sends its ordinary Enter/Escape events before the hold threshold; save before
using it. Action meanings depend on the running game and its ScummVM keymap.

FIL requires the keyboard-enabled runtime built by the current builder. The old
Debian binary bundle lacks this compiled feature and cannot gain it through an
input-only update. Rebuild/install the full runtime once; its checks require the
`VirtualKeyboard` feature and valid `vkeybd_default.zip`/`vkeybd_small.zip` packs.
These are installed under the runtime's `share/scummvm` directory, which the
launcher already passes through `--extrapath`. Touch keys to type text, then close
the keyboard to resume the game. A USB keyboard remains supported.

Touch and panel share a pointer. Place the additional fingers within 120 ms of
the first contact, then lift all fingers within 500 ms to right/middle-click.
The first recognized finger supplies the click position. Moving any finger more
than 12 screen pixels cancels a multi-finger tap. Extra fingers arriving after
one has lifted, replaced contacts and four or more fingers also cancel it.

A quick single tap clicks on release. Holding one finger for 120 ms presses the
left button, even without motion; moving it more than 12 pixels starts a left
drag immediately, pressing at the previous pointer position before moving.
Once a left hold/drag begins, additional fingers are ignored. If the primary
finger lifts while another remains, the adapter releases its left press and
waits for all fingers to lift before accepting another gesture. Touch and panel
maintain independent button ownership, so releasing one does not cancel the
other's hold. REC remains available for physical right-click.

## Configuration and calibration

Edit `config/input.json` under the configured data directory, then stop/start
ScummVM. The data directory is recorded in `/media/internal/apps/scummvm/data-dir`.
Updates preserve this file. The shipped defaults are in `config/input.json` in
this repository.

- `enabled: false` disables the adapter entirely, retaining ordinary SDL input.
- `panel.enabled: false` disables buttons/encoders while retaining the touch bridge
  and volume controls. Set `volume.enabled: false` too to disable all panel access.
- `touch.device: "auto"` selects one kernel touchscreen marked as direct input.
  No match logs a warning and leaves panel/USB input available. Multiple matches
  refuse startup; select an explicit `/dev/input/eventN` in that case. Event
  numbers may change after reboot. `"off"` disables the bridge.
- `touch.rotation` accepts 0, 90, 180 or 270 degrees. Default 0 corrects the
  observed reversed touch movement with the former 180 setting. Display-plane
  rotation and touch coordinates must be calibrated independently. `swap_xy` swaps raw
  normalized axes before rotation. Raw axis minima/maxima are queried from the
  device, so nonzero origins are supported.
- `touch.double_tap_radius_px` defaults to 24 screen pixels, including in older
  configs without this setting. A second press within 500 ms of the first press
  and within this radius uses the first press's coordinates. This accommodates
  finger placement variation with ScummVM 2.7.0's GUI, which requires less than
  3 pixels of separation. No extra clicks are generated. Movement beyond the
  radius during the second contact resumes normal dragging; multi-finger gesture
  mode uses its smaller 12-pixel drag threshold. Drags, multiple fingers and
  input overruns clear the tap history.
  Set the radius to 0 to disable; accepted range is 0–100. Game double-click
  timing still depends on the engine. Physical double-tap behavior needs testing.
- `touch.multi_finger_taps` defaults to true, including in preserved older
  configs. Type-B multitouch devices support the gestures above. Set it to false
  for immediate left down/up with extra fingers ignored. Legacy single-touch
  devices retain immediate left down/up regardless of this setting.
- `touch.gesture_window_ms` defaults to 120; accepted range is 20–300. This sets
  the interval for adding fingers and the stationary left-hold delay. Multi-finger
  taps never emit a preliminary left-click, and click only after all fingers lift.
- `screen` defaults to `[1024, 600]`, matching the inspected display. The adapter
  outputs pixel coordinates for SDL 2.26's KMSDRM/evdev backend. Pixel (0,0) is
  represented as (1,0) to avoid that backend dropping an all-zero mouse frame.
  Every virtual mouse frame also forces both final axes through the kernel's
  unchanged-value filter. This prevents SDL 2.26's per-frame axis reset from
  losing the stationary axis during dragging or button release. Intermediate
  axis values are sent without a synchronization event, so SDL presents only
  the final pointer position.
- Encoder `sign: -1` reverses a direction. Adjust `pixels_per_step`,
  `fine_pixels_per_step`, and `transitions_per_step` if needed after testing.
- `panel.buttons` accepts the supported `KEY_*`/`BTN_*` names, `fine`, or `none`.
  Join chord components with `+`, modifiers first, for example
  `KEY_LEFTCTRL+KEY_F5`. Shared modifiers are retained while another mapped
  button still holds them.
  Supported keys include letters, digits, F1–F12, arrows, Escape, Enter, Space,
  Tab, Backspace, Home, End, Page Up/Down, Delete and left Ctrl/Shift/Alt.

Read-only touch inspection after installing the update:

```sh
ssh gr2@10.55.0.1 'sudo python3 /media/internal/apps/scummvm/current/input-session.py --inspect'
```

This reports kernel touch devices and raw ranges. It never grabs a touchscreen,
opens the panel, or reads SPI/I2C. If no device appears, collect
`cat /proc/bus/input/devices`; the bridge cannot supply a missing kernel driver.
Session logs are under `logs/session.log` in the data directory.

## Physical volume knobs

Master controls a ScummVM-only ALSA software gain stage before the onboard DAC.
It uses the inspected cubic knob curve, an -80..0 dB range, and silence below the
range. This attenuates the application's PCM audio, including the signal reaching
headphones. Game-specific music/speech/effect balances remain in ScummVM's GUI.
External MIDI instruments do not pass through this PCM gain stage.

Phones separately controls the onboard headphone amplifier through its native
ALSA `Master` element, using the inspected curve, ADC deadband and small stereo
level steps. Master movement does not rewrite the headphone-amplifier level.
There is no physical fader mapping. Analog volume changes still need listening
tests; no claim of silent knob movement is made.

`volume.enabled` defaults to true, including for existing input configs that do
not have a `volume` section. Set `"volume": {"enabled": false}` to retain only
touch/buttons/encoders. Volume requires the onboard card and ALSA audio backend.

No additional panel reader is started. The session snapshots/restores ADC
registers and the headphone mixer. It creates a private ALSA user control named
`ScummVM GR2 Master Playback Volume`, initializes it before playback, and removes
it on exit. An already existing compatible control is restored instead. Conflicting
controls are refused. Only the ScummVM child receives a temporary ALSA configuration
under the data cache; system/user ALSA configuration files are never changed.

The adapter records `cache/volume-state.json` with raw knob values and applied
levels. Use this file for diagnostics while running; do not start a second ADC
reader. Initial knob samples are required before launching ScummVM, and ADC/mixer
errors stop the session so cleanup runs before vendor services are restored.

## Ownership and cleanup

Stop other applications using display/audio/panel through their own launchers
before starting ScummVM. The adapter checks the CM4 model and vendor firmware
fingerprint, acquires `/run/lock/gr2-panel.lock`, and refuses panel access if the
vendor engine or another process has the SPI/GPIO/I2C devices open. Other panel
applications must cooperate with the same lock; the lock cannot prevent an
uncooperative process from opening hardware later.

The adapter grabs the real touchscreen for the session, preventing duplicate
native touch events while it emits mouse events. It handles legacy single touch
and type-B multitouch. An event overrun releases the click, queries kernel state,
and waits for all contacts to lift. A device/read failure stops ScummVM. Cleanup
stops the child, restores the headphone mixer, removes/restores the private gain
control, restores ADC/SPI/GPIO, ungrabs touch, releases held input and destroys
the virtual devices before the service restores vendor applications. There is
no separate persistent panel service.

If the adapter refuses startup, set `enabled` to false in its data-directory
configuration and restart to recover ordinary USB input. For failed touch only,
set `touch.device` to `"off"`; if the panel guard fails, set `panel.enabled` false.
If the hardware guard fails, disable `volume.enabled` as well before retrying.
The normal remote `--stop` command remains available.

## Attended device checks

1. In the launcher, touch each corner and the center. Verify cursor alignment,
   one click per tap, and a continuous hold/drag. Correct the transform if needed.
   Double-tap a game with slightly different finger positions; verify it opens.
   Check nearby separate selections, slow taps and dragging after the second tap.
   Check two-finger right-click and three-finger middle-click in a game that uses
   them. Confirm no left action occurs first. Verify movement cancels a chord,
   and that adding fingers during an established left drag does not change it.
2. Verify OP/TOP1 directions, SHIFT fine movement, OP-push drag and REC right-click.
   Verify every mapped button and wheel action; several encoder positions have
   not previously been exercised on this unit.
3. Check ScummVM menus and an owned game, including save/load and virtual keyboard.
4. Save, exercise the held exit gesture, and confirm the original instrument
   returns. Test remote stop and a normal application exit too.
5. With game audio playing, turn Master and Phones independently, including mute
   and full travel. Check audible response and the live volume-state file. Exit
   and confirm the original instrument's headphone level is restored.

Implementation references:

- https://docs.kernel.org/input/uinput.html
- https://docs.kernel.org/input/event-codes.html
- https://docs.kernel.org/input/multi-touch-protocol.html
- https://github.com/libsdl-org/SDL/blob/release-2.26.5/src/core/linux/SDL_evdev.c
- https://github.com/systemd/systemd/blob/v252/src/udev/udev-builtin-input_id.c
- https://docs.scummvm.org/en/latest/use_scummvm/keyboard_shortcuts.html
- https://www.alsa-project.org/alsa-doc/alsa-lib/pcm_plugins.html
