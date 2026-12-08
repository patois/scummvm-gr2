# Project instructions

This is the standalone ScummVM GR-2 installer repository. Keep it independent
of other application repositories and installations. Distilled hardware findings
live in docs/GR2_PLATFORM_NOTES.md.

The target is the inspected CM4 GR-2, Debian 12 ARM64, glibc 2.36, 1024x600 DSI.
Read docs/DEVELOPMENT.md and docs/VALIDATION.md before deployment work. Distinguish
earlier hardware observations from results actually verified in ScummVM.

Build/package in a separate Debian 12 ARM64 build machine. Never run apt or modify firmware,
boot settings, global ALSA configuration, or overlay mounts on the instrument.
Keep downloaded runtimes, game files, logs, caches and personal saves out of Git.

Use IDA MCP directly for binary analysis if required; do not invoke REA. Do not
start multiple readers of the panel SPI/I2C hardware. Ask the user to stop any
other application using the display, audio or panel through its own launcher.
Preserve the vendor service snapshot and restore it on failure and normal exit.

Test with `python3 -m unittest discover -s tests -v`; syntax-check changed shell
scripts with `bash -n`. Do not claim physical validation based on local tests.
