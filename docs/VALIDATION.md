# Validation status

Date:2026-12-04. Local host:macOS; no game interaction has been validated by the agent.

## User-reported device result

The user reports that installation succeeded and ScummVM is running on the GR-2.
This establishes a reported baseline installation/startup result. It does not
validate audio, games or save persistence. After exiting to the instrument and
restarting ScummVM, the user reported reversed touch and encoder movement. After
direction correction and the drag-release fix, the user reports that input works
nicely. Volume controls have now been deployed; audible response needs user testing.
The user subsequently confirmed the keyboard-enabled build works after receiving
the bundle and reinstall instructions. Individual game text-entry cases remain
untested by the agent.

## Passed locally

- Double-tap regression tests cover nearby press alignment, second-contact drag
  escape, and exclusion of slow/distant taps, disabled tolerance and prior drags.
  This touch-adapter change has not been deployed or physically validated.
- Multi-finger gesture tests cover right/middle-click without preliminary left
  clicks, first-finger placement, deferred single taps and double-tap alignment,
  stationary hold timers, drag event order, ignored extra fingers during dragging,
  panel button ownership, preserved-config defaults, startup contact suppression
  and overrun cleanup. Cancellation cases include motion, four fingers, timeout,
  late/replaced contacts, adding fingers after lift and incomplete coordinates.
  These gestures have not been deployed or physically validated on the GR-2;
  three-contact detection and game-specific right/middle actions remain unverified.

- 63 unit/integration tests: archive/checksum and per-file manifest roundtrip;
  executable permissions; modified/extra-file rejection; traversal, links and
  duplicate archive-member rejection; command-line validation; harmless stop of
  absent service; invalid startup arguments rejected before service changes; requested vendor
  restoration; application-local launcher paths/audio defaults; hardware-profile
  consistency, quadrature and volume reference calculations.

- Bash syntax checks for the builder, host transport, installer and target helpers.
- Python source syntax checks.
- Remote command tests use a fake transport. They do not prove SSH connectivity.
- Confirmation tests verify all four host deployment/game scripts cancel without
  connecting on a negative answer or EOF; start/stop prompts show the destination
  and action. Tests cover typed confirmation, `--yes`, the default host/port,
  named overrides and legacy positional host/port arguments.
- Service tests use fake systemctl/id/flock commands and do not touch the device.
- Input tests cover touch rotation/range conversion, tap/drag order, multitouch
  ownership, legacy touch, event-overrun handling, shared click/modifier ownership, button
  debounce, startup-held suppression, fine movement, held recovery, hardware-owner
  refusal, uinput packet layout, and child cleanup before panel restoration.
- A drag/release regression models Linux filtering unchanged ABS values and
  SDL 2.26 clearing mouse axes after each SYN_REPORT. It checks horizontal and
  vertical drag endpoints, release, wheel frames and screen-edge bounds. The
  virtual mouse forces both final coordinates through that filter in every
  frame; intermediate coordinates have no SYN_REPORT.
- Input-update integration tests use a fake runtime/checker and service state.
  They verify a new manifested release, retained original release and userdata,
  preserved custom input settings, and refusal to update a running application.
  Ownership tests mock `id` and `chown` to verify recursive, non-dereferencing
  ownership requests for the application and external data directory, and safe
  failure when `gr2` is missing. They do not change host/device ownership.
- Volume tests cover the cubic/dB curve, mute endpoints, ADC channel separation,
  deadband, missing startup samples, private ALSA config, user-control creation
  and removal, restoration of existing controls, rejection of hardware controls,
  initialization failure and child shutdown before mixer/ADC restoration.
- Keyboard runtime-check tests require the executable's `VirtualKeyboard` feature
  and both readable layout archives with their XML at the archive root. They
  reject an old binary even if layouts are supplied, missing/corrupt archives,
  unrelated XML and a layout stored only in a nested directory. SDL and the
  executable are mocked in these local tests.
- Installer tests cover the persistent default prefix and refusal to install on
  an absent internal mount, a read-only mount, a volatile filesystem or a runtime
  mount with execution disabled. Mount commands are mocked in these tests.
- Game-upload tests cover local ZIP preparation and wrapper removal, unsafe paths,
  duplicate entries, tar links/special files and ZIP symlinks, installation/data
  directory discovery, missing-folder and existing-destination refusal, staged
  publication and cleanup. Fake SSH transport verifies checks precede upload and
  staging uses the games disk. Ownership uses the local test identity as a stand-in
  for gr2; these tests do not establish an actual GR-2 transfer.
- An old-runtime refresh regression verifies that current installer, input,
  volume and default configuration files are added to a verified baseline payload,
  preserving executable runtime bytes, recording provenance and resealing a
  valid manifest. Host installation now performs this refresh automatically.
- A fake-transport installation test starts with an old baseline bundle and
  inspects the actual upload archive: current touch/volume modules, defaults and
  persistent-path installer are present while the original runtime bytes remain
  unchanged. It does not open a network connection.
## Recorded build result

The Debian 12 ARM64 source build completed with virtual keyboard support and
both keyboard layout packs. Build-only runtime checks do not establish device
input or audio behavior. Physical acceptance is reported separately.

## Verified on the connected GR-2

- Read-only inspection over SSH, using the existing installer host-key record,
  confirmed the active original ScummVM service and configured data directory
  `/opt/scummvm-gr2/userdata`.
- Kernel input device `/dev/input/event4` is `1-0014 Goodix Capacitive TouchScreen`,
  marked direct input, supporting type-B multitouch and legacy coordinates.
  Queried multitouch axis ranges are X 0–799 and Y 0–479. `/dev/uinput` exists.
  Inspection did not grab touch or open SPI/I2C.
- The vendor engine SHA-256 matches the hardware profile. The installed original
  bundle verified as `d45dab064e711f9338077d9a55567104606cd46a818702ab616891c7273152eb`.
- With the user's explicit approval after saving, a stop/update/restart was
  attempted. The target confirmed ScummVM stopped and vendor services restored,
  then verified the original bundle. The connection timed out while preparing
  the new release. Subsequent TCP connections timed out; the user reported a
  ScummVM display, which does not establish which release or process was active.
  Later inspection after the user exited to the instrument and restarted ScummVM
  confirmed deployment completed: release
  `403d894528cc6cbea4d32d3e48169814a59538c12704fa53fa7bd9554e6c94d8`
  was active, with touch detection and input-adapter readiness logged. The display
  reports a 1024x600 mode. Its input configuration still used touch rotation 180.
- After the user confirmed both touch and pointer encoders were reversed, the
  live input config was backed up to `config/input.json.before-direction-fix`.
  Touch rotation was changed to 0; OP/TOP1 encoder signs to -1; wheel sign was
  retained. A detached systemd job completed the approved stop/start. The new
  ScummVM service is active and its log confirms touch rotation 0 and adapter
  readiness. Repository defaults match. Correct physical direction awaits user
  confirmation.
- During restart, `rs.service` remained in its stop transition for over 55 seconds
  with the vendor engine still present. Its logs showed USB gadget removal and
  recreation. The detached job survived this transition and finished successfully.
- The updater was subsequently changed locally to share unchanged runtime files
  using hard links, unlink replacements before writing, and avoid a second full
  runtime copy during installation. Tests verify the original release remains
  valid and unchanged. This revised updater was deployed with the drag-release
  fix below.
- The drag-release fix was installed as release
  `815b35a37701d463a33e652dc6763fc884a87f13c1ccb2449a745b0870b9cd18`.
  Its detached update job completed successfully, and ScummVM is active with
  touch rotation 0 and input-adapter readiness logged. The change forces final
  X/Y values through kernel ABS de-duplication on motion, button and wheel frames
  to accommodate SDL 2.26's axis reset. The user subsequently confirmed the input
  works nicely.
- Read-only audio inspection confirmed stereo S16_LE at 48 kHz on audioinjectorpi,
  and the hardware Master element's 0–127 headphone range. An application-owned
  software control was created, initialized at mute and removed without touching
  the ADC or headphone level.
- A separate on-device test used the installed runtime's libraries and an ALSA
  null sink: softvol processed stereo PCM, retained preinitialized gain 197 and
  cleaned up its control. No hardware audio was emitted by this test.
- The volume-enabled release
  `a67c972456099b99e052b4ff93dd14844b57a91adfb22d0784c8ddc2e4a9209a`
  was installed successfully and ScummVM is active. The existing session adapter
  reads ADC channels 3/4, with startup samples Phones 53341 and Master 4020.
  Runtime status and independent ALSA reads agree on headphone level 122 and
  software gain index 23. Touch rotation remains 0. No second hardware reader was
  used. Audible response and physical volume cleanup await attended checks.
- Read-only storage inspection confirmed `/media/internal` is `/dev/mmcblk0p3`,
  labelled `GR-2-DATA`, Btrfs, read/write without `noexec`, mounted by fstab, with
  about 53 GB available. `/` uses a tmpfs-backed overlay, including `/opt` and
  `/tmp`. The user selected `/media/internal/apps/scummvm` for future installs.
  Installer/host defaults and documentation were updated locally. At the user's
  request, no live migration, installation, service transition or game/save copy
  was performed for this path change; the user will reinstall manually.
- Following the user's manual persistent reinstall, inspection found the original
  baseline release active with no input adapter or input config. This explained
  the missing touch and volume support; the kernel still exposed the Goodix
  touchscreen. Current support was restored with the update workflow at
  `/media/internal/apps/scummvm`, yielding release
  `019485e27bfc0bc1536719e700f93b27c7407968a66bd1f406f98a3fad26118a`.
  The service is running, logs confirm touch rotation 0 and volume/input readiness,
  and live volume status reports Master index 229 and Phones 113. An ALSA read
  independently confirms software gain 229. Physical retest remains with the user.

OpenSSH initially failed locally with `No user exists for uid 501`. Direct
connections from the installed SSH library also failed. An approved system `nc`
connection carrying that library's SSH traffic succeeded, with host-key checking
retained; no repository transport changes were required for this session.

## Not performed

- On-device transfer using `install-game.sh` or detection/play of an uploaded game.
- Agent-observed on-device execution of the keyboard-enabled bundle, physical
  FIL activation and touchscreen typing into games; the user confirmed it works.
- Independent agent verification of physical GR-2 rendering, audio or game execution.
- Complete physical touch/panel validation, persistent saves and failure recovery
  on-device. Adapter startup is verified and the user reports corrected input
  works nicely; individual game bindings and all controls still need coverage.
- Audible volume response, analog knob noise, and physical mixer/ADC restoration
  after leaving the volume-enabled session.

The platform notes report earlier GR-2 hardware findings with explicit
provenance. Those findings must not be presented as ScummVM validation.

## Physical owner confirmation, 2026-12-08

The owner confirmed touchscreen/panel controls, ScummVM Quit returning to the
launcher, both launcher recovery gestures, and Master/Phones volume response.
These observations cover the tested installation; other interaction tests
explicitly marked pending above remain pending.
