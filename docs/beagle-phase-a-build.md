# BeagleStream Server Phase A Build

This fork keeps upstream Sunshine as the default build. Beagle Control Plane
integration is opt-in via `BEAGLE_INTEGRATION`.

## Ubuntu 24.04 build host

Install the build prerequisites used for the Phase A verification build:

```bash
sudo apt-get update
sudo apt-get install -y \
  build-essential cmake git pkg-config curl \
  libssl-dev libcurl4-openssl-dev libopus-dev \
  libminiupnpc-dev libcap-dev libnuma-dev libva-dev libvdpau-dev \
  libdrm-dev libevdev-dev libxtst-dev libx11-dev libxrandr-dev libxfixes-dev \
  libayatana-appindicator3-dev libnotify-dev \
  libxcb1-dev libxcb-shm0-dev libxcb-xfixes0-dev libxcb-randr0-dev \
  libxcb-shape0-dev libxcb-image0-dev libxcb-keysyms1-dev \
  libxcb-icccm4-dev libxcb-render-util0-dev
```

Initialize the submodules needed by the Linux server build:

```bash
git submodule update --init \
  third-party/doxyconfig \
  third-party/glad \
  third-party/googletest \
  third-party/inputtino \
  third-party/libdisplaydevice \
  third-party/moonlight-common-c \
  third-party/nanors \
  third-party/nv-codec-headers \
  third-party/Simple-Web-Server \
  third-party/TPCircularBuffer \
  third-party/tray \
  third-party/wayland-protocols
git -C third-party/moonlight-common-c submodule update --init enet nanors/deps/simde
```

## Beagle build

For a release build on a full Sunshine build host:

```bash
cmake -S . -B build/beagle-release \
  -DBEAGLE_INTEGRATION=ON \
  -DCMAKE_BUILD_TYPE=Release
cmake --build build/beagle-release --target sunshine -j"$(nproc)"
```

For a minimal CI/dev host without CUDA, Vulkan, Wayland portal or tray support:

```bash
cmake -S . -B build/beagle-check \
  -DBEAGLE_INTEGRATION=ON \
  -DBUILD_TESTS=OFF \
  -DBUILD_DOCS=OFF \
  -DNPM_OFFLINE=ON \
  -DSUNSHINE_ENABLE_CUDA=OFF \
  -DCUDA_FAIL_ON_MISSING=OFF \
  -DSUNSHINE_ENABLE_VULKAN=OFF \
  -DSUNSHINE_ENABLE_WAYLAND=OFF \
  -DSUNSHINE_ENABLE_PORTAL=OFF \
  -DSUNSHINE_ENABLE_TRAY=ON
cmake --build build/beagle-check --target sunshine -j"$(nproc)"
```

The service loads its settings from `/etc/beagle/stream-server.env`. Keep this
file readable only by root. The default TLS policy verifies the certificate
chain and the manager hostname.

On a private installation, provisioning can set `BEAGLE_MANAGER_PINNED_PUBKEY`
to a single `sha256//` digest of the manager's public key in DER SubjectPublicKeyInfo
format, encoded as base64. Use the same trusted key as the installation callback.
With a pin configured, the broker requires HTTPS and authenticates the manager
by that key, including on hosts with a self-signed certificate. A different key
blocks registration and policy retrieval. Update the pin through the trusted
provisioning channel when rotating the manager key. The legacy local test option
`BEAGLE_TLS_INSECURE=1` cannot override a configured pin.

Run `python3 tests/integration/beagle_broker_tls.py` with g++, libcurl,
Boost.Log, nlohmann-json and OpenSSL to check the native client locally.

## Release DEB

After the package build and broker tests pass, pushes to `beagle/phase-a`
publish a commit-specific release. The default guest provisioning URL is

```text
https://github.com/meinzeug/beagle-stream-server/releases/latest/download/beagle-stream-server-latest-ubuntu-24.04-amd64.deb
```

The release workflow targets the full build commit and verifies the remote
`beagle-v0.1.0-<short-sha>` tag. A pre-existing tag pointing elsewhere
stops publication before any assets are replaced. When auditing earlier
releases, compare the tag with the source commit in the build log and check
the downloaded asset against `SHA256SUMS`.
