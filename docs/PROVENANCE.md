# Provenance

Project created 2026-12-03 as a standalone ScummVM installer for the GR-2.

Hardware reference code and platform notes were distilled from earlier GR-2
hardware work and original-firmware inspection. Those earlier observations are
not evidence of ScummVM validation. This repository includes small hardware
implementations and findings, not the original instrument application or firmware.

`hardware/gr2_hardware.py` extracts PanelSPI/PanelADC from gr2_panel_daemon.py,
PhonesMixer and its gain conversion from gr2_panel_volume.py, and physical bit
maps/Quadrature from gr2_panel.py. The guarded session adapter owns this hardware
access during ScummVM input/volume operation.
`host/ssh-auth.exp` adapts the tested public-default credential transport.
The library collector and session scripts use the established native-libc/GPU
and restoration approach, with independent ScummVM prefixes and unit names.

ScummVM is compiled from Debian 12's source package in the dedicated ARM64 builder.
Debian's configure rules are retained with `--enable-vkeybd` added; the source
version and build configuration are recorded. Runtime data and keyboard packs
are installed from that source build. Dependent libraries come from the builder's
Debian packages. Package versions, installed copyright notices and the library
inventory are bundled with each release. No games, firmware binaries, IDA
databases, personal saves or downloaded runtime archives are tracked here.

Reference documentation:

- https://docs.scummvm.org/en/latest/advanced_topics/command_line.html
- https://github.com/scummvm/scummvm/blob/master/configure
- https://wiki.libsdl.org/SDL2/README-linux
- https://wiki.libsdl.org/SDL2/SDL_HINT_RENDER_DRIVER
