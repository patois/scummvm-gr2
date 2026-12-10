FROM debian:12@sha256:1d04200c2ece1d4d75a2a6f8e11ebce7d86a2ae28b34bb2c9cbb3ee9f4953e75
ENV GR2_BUILD_ENV=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
ARG DEBIAN_SNAPSHOT=20261201T000000Z
COPY tools/configure-build-apt.sh /tmp/configure-build-apt.sh
RUN DEBIAN_SNAPSHOT="$DEBIAN_SNAPSHOT" bash /tmp/configure-build-apt.sh
COPY tools/install-build-deps.sh /tmp/install-build-deps.sh
RUN bash /tmp/install-build-deps.sh
RUN mkdir -p /usr/local/share && dpkg-query -W > /usr/local/share/port-build-packages.txt
COPY . /integration
WORKDIR /integration
ENTRYPOINT ["/bin/bash", "/integration/build.sh"]
