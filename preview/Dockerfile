# Batocera's EmulationStation, built at the revision that ships in Batocera 44.
FROM debian:trixie-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends \
	build-essential ca-certificates cmake gettext git pkg-config \
	libasound2-dev libboost-all-dev libcurl4-openssl-dev libfreeimage-dev libfreetype-dev \
	libfribidi-dev libgl1-mesa-dev libpugixml-dev libsdl2-dev libsdl2-mixer-dev libvlc-dev \
	libvlccore-dev rapidjson-dev vlc-bin
ARG ES_REV=04b2a9e6cee66e1b89434b8a2cfa23d952875e53
RUN git init -q /src && cd /src \
	&& git remote add origin https://github.com/batocera-linux/batocera-emulationstation.git \
	&& git fetch -q --depth 1 origin $ES_REV && git checkout -q FETCH_HEAD \
	&& git submodule update -q --init --recursive --depth 1
RUN mkdir /build && cd /build \
	&& cmake /src -DBATOCERA=ON -DGL=ON -DDISABLE_KODI=ON -DCEC=OFF -DCMAKE_BUILD_TYPE=Release \
	&& make -j"$(nproc)"

FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
	imagemagick libasound2 libcurl4 libfreeimage3 libfribidi0 libgl1 libgl1-mesa-dri \
	libpugixml1v5 libsdl2-2.0-0 libsdl2-mixer-2.0-0 libvlc5 vlc-plugin-base \
	x11-apps xdotool xvfb \
	&& rm -rf /var/lib/apt/lists/*
COPY --from=build /src/emulationstation /usr/bin/emulationstation
COPY --from=build /src/resources /usr/share/emulationstation/resources
COPY es_systems.cfg /usr/share/emulationstation/es_systems.cfg
COPY run.sh /run.sh
ENTRYPOINT ["/run.sh"]
