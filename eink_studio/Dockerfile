# One image for the Home Assistant app and standalone use.
# In HA, Supervisor supplies BUILD_FROM through build.yaml; standalone builds use python:3.12-slim.
ARG BUILD_FROM=python:3.12-slim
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
COPY rootfs/run.sh /run.sh
RUN chmod a+x /run.sh

ENV PYTHONUNBUFFERED=1
EXPOSE 8099 8766
CMD [ "/run.sh" ]
