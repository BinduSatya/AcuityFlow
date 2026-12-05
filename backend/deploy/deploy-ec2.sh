#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/acuityflow
for file in .env backend/.env compose.yaml; do
    if [[ ! -s "$file" ]]; then
        echo "Missing deployment file: $file" >&2
        exit 1
    fi
done

compose=(sudo docker compose --env-file backend/.env --env-file .env)
"${compose[@]}" config --quiet

# Run the new image's migration command before updating API and worker containers.
if ! "${compose[@]}" build migrate \
    || ! "${compose[@]}" up -d --wait --wait-timeout 180 db \
    || ! "${compose[@]}" run --rm --no-deps migrate \
    || ! "${compose[@]}" up --no-build -d --wait --wait-timeout 180; then
    "${compose[@]}" ps -a || true
    "${compose[@]}" logs --no-color --tail 80 db migrate api worker || true
    exit 1
fi

curl --fail --silent --show-error --retry 10 --retry-delay 2 --retry-connrefused \
    http://127.0.0.1:8000/ready
echo
"${compose[@]}" ps -a
