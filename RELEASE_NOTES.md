## ScummVM for GR-2 · Beta 1

Download **scummvm-gr2.tar.gz**, its **.sha256** file and **scummvm-gr2-source.tar.gz**.
The first archive is the ARM64 runtime. The source archive includes the host installer.
Keep the runtime and checksum side by side. Extract the source archive, read README.md
and close ScummVM before updating. From the extracted source directory, run

```sh
bash remote-install.sh --bundle ../scummvm-gr2.tar.gz
```

This beta uses Debian ScummVM 2.7.0 with virtual keyboard support. Bring your own games.
The Debian source archive includes upstream code, library sources and copyright notices
for rebuilding. It is optional for installation. No firmware or games are included.

This unofficial beta has no new physical-device validation. Include the release tag,
game engine and reproduction steps in bug reports. Please omit game files and saves.
