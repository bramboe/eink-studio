# One image for the Home Assistant app and standalone use.
# In HA, Supervisor supplies BUILD_FROM through build.yaml; standalone builds use python:3.12-slim.
ARG BUILD_FROM=python:3.12-slim
FROM ${BUILD_FROM}

WORKDIR /opt/picpak
COPY app/requirements.txt ./requirements.txt
RUN pip3 install --no-cache-dir -r requirements.txt

COPY app/ ./
COPY rootfs/run.sh /run.sh
RUN chmod a+x /run.sh

ENV PYTHONUNBUFFERED=1
EXPOSE 8099
CMD [ "/run.sh" ]
