#!/bin/sh
# Puts one server image live on the VPS, as the fhockey user (GitHub's Deploy workflow runs it over SSH):
#
#   ~/fh/deploy.sh <tag>        e.g. the commit sha CI pushed: ghcr.io/tableu/fantasy-hockey-server:<tag>
#   ~/fh/deploy.sh --rollback   back to the image that was live before the last deploy
#
# Pulls the image, retags it localhost/fantasy-hockey-server:live (what fh-server.container runs),
# restarts the server and waits for GET /health. If the server does not answer in 90 s, the previous
# image goes back and the script fails, so the workflow shows red. The data, the database and the
# secrets are not touched: they live in /srv/fh/, outside the image.
set -eu

REPO=ghcr.io/tableu/fantasy-hockey-server
LIVE=localhost/fantasy-hockey-server:live
PREVIOUS=localhost/fantasy-hockey-server:previous
LOG=/srv/fh/data/logs/deploys.log

healthy() {
    i=0
    while [ $i -lt 45 ]; do
        if curl -fsS -o /dev/null http://127.0.0.1:8000/health; then return 0; fi
        sleep 2; i=$((i + 1))
    done
    return 1
}

restart() {
    systemctl --user restart fh-server.service
}

if [ "${1:-}" = "--rollback" ]; then
    podman tag "$PREVIOUS" "$LIVE"
    restart
    healthy && echo "$(date -Is) rolled back" >> "$LOG" && echo "rolled back" && exit 0
    echo "rolled back, but the server is not answering: journalctl --user -u fh-server" >&2
    exit 1
fi

TAG=${1:?usage: deploy.sh <tag> | --rollback}
podman pull "$REPO:$TAG"
if podman image exists "$LIVE"; then podman tag "$LIVE" "$PREVIOUS"; fi
podman tag "$REPO:$TAG" "$LIVE"
restart

if healthy; then
    echo "$(date -Is) $TAG live" >> "$LOG"
    echo "$TAG is live"
    podman image prune -f > /dev/null      # untagged old builds; :previous stays
    exit 0
fi

echo "$TAG did not answer on /health; putting the previous image back" >&2
journalctl --user -u fh-server.service -n 30 --no-pager >&2 || true
if podman image exists "$PREVIOUS"; then
    podman tag "$PREVIOUS" "$LIVE"
    restart
    healthy && echo "previous image is back" >&2
fi
echo "$(date -Is) $TAG FAILED, previous restored" >> "$LOG"
exit 1
