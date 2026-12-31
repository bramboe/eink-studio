# One image for the Home Assistant app and standalone use.
# In HA, Supervisor supplies BUILD_FROM through build.yaml; standalone builds use python:3.12-slim.
ARG BUILD_FROM=python:3.12-slim

# The search behind photos in 16 shades is C; only what comes out of the compiler goes into the app's image.
FROM ${BUILD_FROM} AS shades
RUN if command -v apk >/dev/null; then \
      apk add --no-cache gcc musl-dev; \
    else \
      apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev; \
    fi
COPY app/eink_studio/render/shades_search.c /tmp/
# The same flags as in render/shades.py.
RUN cc -O3 -ffp-contract=off -shared -fPIC -o /tmp/shades_search.so /tmp/shades_search.c

FROM ${BUILD_FROM}

WORKDIR /opt/eink_studio
# Typefaces for the panel renderer (all open licences). Alpine in Home Assistant, Debian standalone.
# Node.js runs Obsidian's own sync program; Debian's is too old for it, so there signing in is not offered.
RUN if command -v apk >/dev/null; then \
      apk add --no-cache font-dejavu font-liberation font-inter font-roboto font-opensans \
        font-montserrat font-merriweather font-jetbrains-mono nodejs npm; \
    else \
      apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core fonts-liberation2 \
        && rm -rf /var/lib/apt/lists/*; \
    fi
COPY app/requirements.txt ./requirements.txt
RUN pip3 install --no-cache-dir -r requirements.txt

COPY app/ ./
COPY --from=shades /tmp/shades_search.so ./eink_studio/render/
COPY rootfs/run.sh /run.sh
RUN chmod a+x /run.sh

ENV PYTHONUNBUFFERED=1
EXPOSE 8099 8766
CMD [ "/run.sh" ]
