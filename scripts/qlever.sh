#!/usr/bin/env bash
# Build a QLever index from N-Quads and serve it (ADR 0019, ADR 0020). Works with docker or podman.
#   scripts/qlever.sh index DIR NAME FILE.nq     # builds DIR/NAME.* (with a text index over literals)
#   scripts/qlever.sh serve DIR NAME [PORT]      # serves it; QLEVER_TOKEN sets the access token
set -euo pipefail
ENGINE=${ENGINE:-$(command -v podman || command -v docker)}
IMAGE=${QLEVER_IMAGE:-docker.io/adfreiburg/qlever:latest}
cmd=$1 dir=$(realpath "$2") name=$3
chmod a+w "$dir"   # the image runs as a non-root user
case $cmd in
  index)
    echo '{"num-triples-per-batch": 1000000, "ascii-prefixes-only": false}' > "$dir/$name.settings.json"
    "$ENGINE" run --rm -v "$dir:/data" -w /data --entrypoint /qlever/qlever-index "$IMAGE" \
      -i "$name" -f "$(basename "$4")" -F nq -p true -s "$name.settings.json" -W ;;
  serve)
    port=${4:-7001}
    "$ENGINE" run -d --name "qlever-$name" -p "$port:$port" -v "$dir:/data" -w /data \
      --entrypoint /qlever/qlever-server "$IMAGE" -i "$name" -p "$port" -t \
      -a "${QLEVER_TOKEN:-change-me}" -m 6GB -c 4GB -s 120s ;;
  *) echo "usage: $0 index|serve DIR NAME [FILE.nq|PORT]" >&2; exit 2 ;;
esac
