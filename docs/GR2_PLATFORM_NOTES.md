# GR-2 platform findings

These findings come from earlier physical GR-2 hardware work and direct IDA
analysis of matching original GR-2 firmware. They are reference observations,
not ScummVM test results.

## Tested platform

- Raspberry Pi Compute Module 4 Rev 1.1; aarch64.
- Debian 12, glibc 2.36; kernel `6.6.78-v8-fastgoodix+` at inspection.
- USB-C exposes network access at `10.55.0.1:22`, plus USB audio and MIDI.
- User/sudo defaults: `gr2` / `gr-2`. Never disable SSH host-key verification.
- Root uses a RAM-backed overlay that discards changes after reboot. The inspected
  persistent data mount is `/media/internal`: `/dev/mmcblk0p3`, Btrfs, label
  `GR-2-DATA`, mounted read/write without `noexec` and listed in fstab. About 53 GB
  was free at inspection. The installer defaults to `/media/internal/apps/scummvm`
  and `userdata/` below it. Do not change the overlay to install applications.
- Original engine `/home/gr2/ursengine` SHA-256:
  `0be6f93707e8ce0e18837732a2795dafc8c8df395d169dc5e04623b7eb6297a4`.

## Display

DRM card0, DSI-1, 1024x600. Observed XR24 scanout pitch4096, plane rotation4
(180 degrees). Earlier SDL application tests showed stripes/broken scanout until synchronized
presentation and double buffering were enabled. The owner confirmed a clean
screen with SDL_VIDEO_DOUBLE_BUFFER=1 and SDL_RENDER_VSYNC=1. These settings are
carried into the ScummVM launcher, but must be verified with its SDL backend.
Use the native graphics stack. Do not install a second kernel/GPU driver stack.

## Audio

`audioinjectorpi` is the onboard analog card, card2 at inspection; two HDMI cards
precede it. Select by stable ALSA ID, not numeric card index. The codec is SSM2603
at I2C bus1/address0x1a. Its ALSA Master element controls headphones, not the
software Master output gain. The UAC2Gadget USB-C audio card is a separate device.
USB network access does not imply host audio is streaming.

Phones comes from ADC channel3, Master from channel4. Vendor curve is
`(raw / 65535)^3`. Vendor Phones raw mixer setting is
`clamp(127 + trunc(20*log10(gain)), 0, 127)`, with zero treated as mute.
Earlier audio tests with a 50ms control-update interval, 30ms ramp and 7168-frame queue
added audible Master delay. Faster publication, a 5ms ramp and 2048-frame sample
queue improved responsiveness. Phones deadband and 1dB slew steps reduced noise;
residual crackling was sample-dependent. Do not promise silent analog changes.
The generic ALSA ZC switch reads on, but the SSM2603 Rev.D datasheet marks its
corresponding bit reserved; do not assume working zero-crossing suppression.

The session adapter now reads both volume knobs. Master uses a ScummVM-only ALSA
software gain stage; Phones uses the hardware mixer. Their audible behavior and
state restoration require ScummVM-specific validation.

## Panel hardware

A complete machine-readable mapping is in hardware/gr2-cm4-profile.json.
Implementations live in hardware/gr2_hardware.py. The new session input adapter
uses PanelSPI, PanelADC and PhonesMixer after ownership checks.

- SPI `/dev/spidev0.1`, mode0, 8 bits, 8MHz; 8-byte transfers.
- GPIO8 latch through `/dev/gpiomem`: low, approximately1us, high, then transfer.
- Received word is little-endian; buttons are active-low. Decoder complements it.
- Vendor startup logical output0 corresponds to all-one wire output. This clears
  LEDs; do not invent LED bit patterns. Preserve GPIO8 mode/level and SPI settings.
- Linux uinput is available. A future ScummVM panel reader must coordinate
  exclusive SPI/GPIO/I2C ownership with all other panel users, using a shared
  hardware-reader lock and process/service guards. A private application lock
  alone cannot prevent another application from accessing the hardware.
- TLA2528 at `/dev/i2c-1`, address0x10. No bus scan or force-address ioctl needed.
- ADC record: big-endian16 average, inverted as `65535 - sample`, followed by
  channel ID in the high nibble of byte3. Channels0/1 CV,2 fader,3 Phones,4 Master.
- Save/restore registers0x10,3,2,0x12. Stop sequencer, set OSR64 and channel tags,
  enable channels0..4, start auto sequencing. No ADC reset/calibration or GPIO
  register writes were needed. Restore the sequencer last, before ursengine starts.
- A 1ms control-loop cadence worked. It is not a hard real-time guarantee.
- GPIO6 physical power button is excluded. Do not repurpose it.

Quadrature positive cycle:00→01→11→10→00 in the complemented panel word.
Validate complete transitions, reject invalid jumps, and cancel reversals rather
than inventing encoder motion. Only OP/TOP1 defaults were physically exercised;
other encoder positions require attended validation in the new mapping.

## Session ownership and recovery

`rs.service` supervises ursengine; `splashscreen.service` may own the display.
Record their states, stop them, terminate remaining ursengine politely, and wait
for actual exit. Run the alternative app as a transient systemd service. Use
ExecStopPost for restoration even when the app crashes or SSH disconnects.
A panel reader must release SPI/GPIO/I2C and restore mixer state BEFORE the vendor
restarts. Joining cleanup can deadlock with an incorrectly chosen systemd After
relationship. Earlier adapter tests used BindsTo without After for this reason.
A held PLAY+PRESET recovery gesture worked in earlier hardware tests. The new
ScummVM input adapter implements it, but needs separate physical validation.

## Unverified for ScummVM

Display presentation/rotation, audible output, touchscreen coordinate transforms,
gamepad navigation, game engines, persistent saves, long sessions, panel mappings,
physical volume integration and USB-stick launch all need ScummVM-specific tests.

Primary references:

- https://docs.kernel.org/input/uinput.html
- https://docs.kernel.org/spi/spidev.html
- https://www.ti.com/lit/ds/symlink/tla2528.pdf
- https://www.analog.com/media/en/technical-documentation/data-sheets/ssm2603.pdf
