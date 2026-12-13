# The plan server's Linux environment, built from the REPO ROOT (context ../.., see /.dockerignore).
#
#   base   Python 3.13 (the PC's version), Microsoft ODBC Driver 18 (the driver both database readers
#          name) and the packages the plan steps import. No code: compose.yaml and compose.dev.yaml
#          mount the repo at /app, so an edit on Windows runs in the container at once.
#   prod   base + the code, for the VPS (Server/deploy/). Data, secrets and the server's own files
#          are not in it: they are mounted from /srv/fh/ over the same paths.
FROM python:3.13-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# ODBC Driver 18 from Microsoft's Debian 12 repository; libgomp1 for LightGBM; tzdata for the
# zoneinfo time zones (Fleaflicker's Eastern week boundaries, TZ in compose.yaml).
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates gnupg libgomp1 tzdata \
 && curl -fsSL https://packages.microsoft.com/config/debian/12/packages-microsoft-prod.deb -o /tmp/ms.deb \
 && dpkg -i /tmp/ms.deb && rm /tmp/ms.deb \
 && apt-get update \
 && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 unixodbc \
 && apt-get purge -y gnupg && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/*

COPY ["Fantasy Hockey AI/Server/requirements.txt", "/tmp/requirements.txt"]
RUN pip install -r /tmp/requirements.txt

WORKDIR /app


FROM base AS prod

COPY . /app
# Every data folder and the two database login files are links into /data and /secrets, the two
# mounts the VPS gives the container (/srv/fh/data, /srv/fh/secrets): one mount, no spaces in the
# host paths, and the root file system can be read-only (anything written elsewhere fails loudly).
# The code finds them where it always has. Server/deploy/README.md lists them.
RUN set -e; cd /app; \
    link() { rm -rf "$1"; mkdir -p "$(dirname "$1")"; ln -s "$2" "$1"; }; \
    link "pipeline/data"                          /data/pipeline-data; \
    link "pipeline/logs"                          /data/logs; \
    link "Fantasy Hockey AI/ModelFeatures/data"   /data/modelfeatures; \
    link "Fantasy Hockey AI/Projections/models"   /data/models; \
    link "Fantasy Hockey AI/Projections/reports"  /data/projections; \
    link "Fantasy Hockey AI/Simulation/reports"   /data/simulation; \
    link "Fantasy Hockey AI/Season/reports"       /data/season; \
    link "Fantasy Hockey AI/Settings"             /data/settings; \
    link "Fantasy Hockey AI/Server/reports"       /data/reports; \
    link "Fantasy Hockey AI/Server/state"         /data/state; \
    link "pipeline/databaseCredentials.txt"                 /secrets/pipeline-credentials.txt; \
    link "Fantasy Hockey AI/ModelFeatures/databaseCredentials.txt" /secrets/modelfeatures-credentials.txt
WORKDIR "/app/Fantasy Hockey AI/Server"
ENV TZ=America/Vancouver
# The live server: the daily jobs on, no copy-back into the PC's SQL Server (the PC pulls instead,
# Server/deploy/pull_db.ps1). compose.prod.yaml / the quadlet files pass the database address.
ENV FH_COPY_BACK_TARGET=""
EXPOSE 8000
CMD ["python", "server.py", "--host", "0.0.0.0", "--jobs"]
