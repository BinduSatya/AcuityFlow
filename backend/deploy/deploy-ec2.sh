#!/usr/bin/env bash
set -euo pipefail

image="${1:?Pass the ECR image URI with digest}"
[[ "$image" =~ ^[0-9]+\.dkr\.ecr\.ap-southeast-2\.amazonaws\.com/acuityflow-backend@sha256:[0-9a-f]{64}$ ]] || {
    echo "Invalid ECR image URI: $image" >&2
    exit 1
}

cd /home/ubuntu/acuityflow
for file in .env backend/.env compose.yaml; do
    if [[ ! -s "$file" ]]; then
        echo "Missing deployment file: $file" >&2
        exit 1
    fi
done

export ACUITY_BACKEND_IMAGE="$image"
export AWS_REGION=ap-southeast-2
# This small root disk fills after several image pushes. Keep images used by
# running containers and the database volumes; old digests remain in ECR.
sudo docker builder prune --all --force >/dev/null
sudo docker image prune --all --force >/dev/null
registry="${image%%/*}"
aws ecr get-login-password --region "$AWS_REGION" |
    sudo docker login --username AWS --password-stdin "$registry"

compose=(sudo env "ACUITY_BACKEND_IMAGE=$image" docker compose --env-file backend/.env --env-file .env)
"${compose[@]}" config --quiet
"${compose[@]}" pull --quiet migrate api worker
if ! "${compose[@]}" up --no-build -d db migrate; then
    "${compose[@]}" ps -a || true
    "${compose[@]}" logs --no-color --tail 80 db migrate api worker || true
    exit 1
fi

# Wait for migrations before replacing the currently running API. A failed or
# missing revision must leave the old API container available for recovery.
migrate_id="$("${compose[@]}" ps -a -q migrate)"
if [[ -z "$migrate_id" ]] || [[ "$(sudo docker wait "$migrate_id")" != 0 ]]; then
    echo "Database migration failed; keeping the current API container" >&2
    "${compose[@]}" ps -a || true
    "${compose[@]}" logs --no-color --tail 80 db migrate api worker || true
    exit 1
fi

if ! "${compose[@]}" up --no-build -d api; then
    "${compose[@]}" ps -a || true
    "${compose[@]}" logs --no-color --tail 80 db migrate api worker || true
    exit 1
fi

worker_started=false
for attempt in 1 2 3 4 5; do
    container_id="$("${compose[@]}" ps -q api)"
    health=unknown
    if [[ -n "$container_id" ]]; then
        health="$(sudo docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container_id")"
    fi
    if [[ "$health" == healthy && "$worker_started" == false ]]; then
        "${compose[@]}" up --no-build -d worker
        worker_started=true
    fi
    worker_id="$("${compose[@]}" ps -q worker)"
    worker_state=unknown
    if [[ -n "$worker_id" ]]; then
        worker_state="$(sudo docker inspect --format '{{.State.Status}}' "$worker_id")"
    fi
    if [[ "$health" == healthy && "$worker_state" == running ]] &&
        curl --fail --silent --show-error http://127.0.0.1:8000/ready; then
        echo
        "${compose[@]}" ps -a
        echo "Backend ready on attempt $attempt/5"
        sudo docker image prune --all --force >/dev/null ||
            echo "Warning: could not prune unused Docker images" >&2
        exit 0
    fi
    echo "Readiness attempt $attempt/5: api=$health worker=$worker_state" >&2
    if [[ "$attempt" -lt 5 ]]; then sleep 15; fi
done

echo "Backend did not become ready after 5 attempts" >&2
"${compose[@]}" ps -a || true
"${compose[@]}" logs --no-color --tail 80 db migrate api worker || true
exit 1
