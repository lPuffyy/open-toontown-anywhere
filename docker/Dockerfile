# Open Toontown (Toontown: Anywhere fork): the whole game server in one image.
#
#   docker build -f docker/Dockerfile -t open-toontown-anywhere .
#
# The image holds the game's code, OtpGo, Panda3D, nginx and the small services around them. It does NOT hold the game's
# resources (the art, sound and DNA files): they are Disney's, so you supply them and mount them (see docker/README.md).

# ---- stage 1: OtpGo, the game's message director, state server, database server and client agent
FROM golang:1.26-bookworm AS otpgo
ARG OTPGO_COMMIT=4e3c702aabb9de496c904d66e3bfba73b1efad69
RUN git clone https://github.com/LittleToonCat/OtpGo.git /src && cd /src && git checkout ${OTPGO_COMMIT}
RUN cd /src && CGO_ENABLED=0 go build -trimpath -ldflags="-s -w -buildid=" \
    -tags no_mongodb,no_mysql,no_postgres,no_websocket,no_redis \
    -o /otpgo .

# ---- stage 2: the server (pure-Go OtpGo binary requires no Boost/libuv/yaml-cpp runtime libraries)
FROM python:3.9-slim-bookworm
# Panda3D 1.11.0.dev4085+shaderpipeline.388 from our own release (see docker/panda3d-server.txt), not from archive.panda3d.org
COPY docker/panda3d-server.txt /tmp/panda3d-server.txt
RUN apt-get update \
 && apt-get install -y --no-install-recommends nginx libgl1 libglib2.0-0 tini libssl3 \
 && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir pytz websockets pywebpush \
 && pip install --no-cache-dir --require-hashes -r /tmp/panda3d-server.txt \
 && rm /tmp/panda3d-server.txt

# the Python side of Panda3D 1.11 (OTP/distributed support and tasks) on top of the wheel
COPY docker/overlay/direct /usr/local/lib/python3.9/site-packages/direct
# the pure-Python stand-ins for the compiled libotp / libtoontown, loaded into every Python process
RUN printf 'import sys\nsys.path.insert(0, "/ot/src")\ntry:\n    import otpy.install\n    otpy.install.install()\nexcept Exception as e:\n    print("otpy install failed", e, file=sys.stderr)\n' > /usr/local/lib/python3.9/site-packages/sitecustomize.py

# the game's code (see .dockerignore: no resources, no databases, no Windows files)
COPY . /ot/src
COPY --from=otpgo /otpgo /ot/src/otpgo/bin/otpgo
COPY docker/auth_service.py docker/wsbridge.py docker/discord_status.py docker/nginx.conf docker/run.sh docker/mod.html /ot/
COPY docker/live.prc /ot/src/etc/live.prc
# OtpGo's client port is opened to the bridge inside the container only
RUN sed 's#bind: 127.0.0.1:7198#bind: 0.0.0.0:7198#' /ot/src/otpgo/config/otp.yml > /ot/src/otpgo/config/otp-linux.yml \
 && chmod +x /ot/run.sh /ot/src/otpgo/bin/otpgo \
 && cp /ot/nginx.conf /etc/nginx/conf.d/default.conf && rm -f /etc/nginx/sites-enabled/default

WORKDIR /ot/src
EXPOSE 80
# resources/ is required; otpgo/databases/ and /ot/data keep the toons, accounts, logs and backups; /ot/web is the browser client's page and packs (optional)
VOLUME ["/ot/src/resources", "/ot/src/otpgo/databases", "/ot/data", "/ot/web"]
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["/ot/run.sh"]
