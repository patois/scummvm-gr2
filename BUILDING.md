# Building and updating scummvm-gr2

The canonical project and archive name is `scummvm-gr2`. Build in a separate
Debian 12 ARM64 environment. The build scripts never install dependencies on
the GR-2. Keep `build/`, `dist/`, downloads, binaries and personal data out of Git.

## Native build scripts (primary workflow)

Download and extract this source distribution on a dedicated Debian 12 ARM64
build machine. Obtain Debian yourself; no OS/container image is distributed.
Never run the build-environment preparation on the GR-2. The preparation script
checks the OS/architecture and pins that builder's APT repositories to the
recorded snapshot before installing its build dependencies.

```sh
sudo bash prepare-build.sh
bash download.sh
bash build.sh
```

`download.sh` fetches/verifies upstream inputs only; `build.sh` builds/packages
from the selected inputs; the installer consumes the user's locally generated
bundle. GrainBrick requires the original application directory; Pianoteq and
SunVox use official binary inputs because their application sources are not
available. Those exceptions are documented below and in the main README.

## Preparing a release

Build the pinned Debian version in a clean builder and keep its signed APT
indexes available. Use a fresh destination for each release. The following
commands verify the runtime, collect the precise source packages for ScummVM
and all bundled libraries, and preserve the package copyright notices.

```sh
python3 tools/bundle.py extract dist/scummvm-gr2.tar.gz build/release-check
python3 tools/release-sources.py build/release-check/payload build/debian-sources
tar -C build -cf dist/scummvm-gr2-debian-sources.tar debian-sources
python3 tools/export-source.py dist/scummvm-gr2-source.tar.gz
(cd dist && for file in scummvm-gr2.tar.gz scummvm-gr2-source.tar.gz scummvm-gr2-debian-sources.tar; do
  sha256sum "$file" > "$file.sha256"
  sha256sum -c "$file.sha256"
done)
```

Publish all three archives and their SHA-256 files together. Keep the runtime
and source packages out of Git. The integration archive includes the installer,
build flags and changes applied to the Debian sources by build-bundle.sh.

## Optional Docker recipes (built by the user)

Install Docker with Linux ARM64 support (native ARM64 or configured emulation).
From this source checkout:

```sh
bash build-container.sh --build-env-only
bash build-container.sh --check-environment
bash build-container.sh
```

The image is `scummvm-gr2:builder`. The wrapper bind-mounts `build/` and `dist/` for
persistent caches and outputs. Input archives/directories are mounted read-only,
including inputs outside the checkout and paths containing spaces. `DOCKER`
may select another Docker executable; `GR2_BUILDER_IMAGE` may select another
image name. `GR2_BUILD_JOBS` defaults to 2. Package installation runs only during
the image build; application builds run as the calling user's UID/GID.

The Dockerfile pins the Debian 12 base image by digest and freezes APT to
snapshot `20261201T000000Z` (override explicitly with `DEBIAN_SNAPSHOT`).
Changing either is a deliberate toolchain update; `/usr/local/share/port-build-packages.txt`
in the image records installed package versions. Preserve the built image (for
example with `docker save`) to retain that exact toolchain. Upstream identities
and input hashes are recorded by the application builder. Generated archive timestamps can change; these scripts do not claim byte-identical
archives. The source inputs, dependency revisions and fixed package snapshot
make the documented build environment reconstructible.

## Upstream versions and rebuilds

The default builds Debian source `2.7.0+dfsg-1` with a checked addition of
`--enable-vkeybd` to Debian's rules. APT verifies source checksums against its
signed repository metadata. `--debian-version VERSION` selects another Debian
source version present in the configured repositories. For newer upstream
releases, use `--version VERSION`, `--ref REF`, or `--source-archive PATH` with
optional `--source-sha256 HASH` / `--source-url URL`. Upstream trees are built
through their configure script, with virtual keyboard support verified before
packaging. Every build records the source version/ref and input provenance.

Use a new/clean build directory when changing an upstream layout. The builder
must reject incompatible patch anchors instead of silently omitting integration
changes. Run the tests after a version change; prior physical acceptance applies
to the previously tested version only. Keep the selected source archives, their
hashes, dependency revisions, patches and the toolchain image for redistribution
and future rebuilds.

## Validation and installation

```sh
python3 -m unittest discover -s tests -v
bash remote-install.sh --bundle dist/scummvm-gr2.tar.gz
```

Close the app before installing. Existing app IDs and userdata locations stay
compatible with earlier installations. Read the main README for runtime
requirements, target-side commands, controls and hardware validation limits.

## Redistributing source

```sh
python3 tools/export-source.py /path/to/scummvm-gr2-source.tar.gz
```

This selects source/build files and license notices and emits a source hash
manifest. Build outputs, downloads and user data are excluded. Retain all upstream licenses and provide the matching application and dependency sources, including integration changes, when their licenses require them.

When adding integration files, include them in the source exporter and the
`.dockerignore` allowlist. Docker contexts exclude local notes and build outputs.
