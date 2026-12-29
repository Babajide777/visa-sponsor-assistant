#!/usr/bin/env bash
# Runs an image as it runs when live, against a throwaway database: read-only disk, and a
# database login that can only read. Usage: ops/test_image.sh IMAGE VERSION
set -euo pipefail

image=$1
version=$2
name=image-test-$$
database_image=$(sed -n 's/^ *image: \(pgvector.*\)$/\1/p' docker-compose.yml)
password=$(openssl rand -hex 16)

cleanup() {
  status=$?
  if [ "$status" != 0 ]; then docker logs "$name-app" || true; fi
  docker rm -f "$name-app" "$name-db" > /dev/null 2>&1 || true
  docker network rm "$name" > /dev/null 2>&1 || true
}
trap cleanup EXIT

sql() { docker exec -i "$name-db" psql -v ON_ERROR_STOP=1 -qtA "$@"; }

docker network create "$name" > /dev/null
docker run -d --name "$name-db" --network "$name" -e "POSTGRES_PASSWORD=$password" \
  "$database_image" > /dev/null
for _ in $(seq 60); do
  docker exec "$name-db" pg_isready -q -h 127.0.0.1 -U postgres && break
  sleep 1
done

docker run --rm --network "$name" \
  -e "DATABASE_URL=postgresql://postgres:$password@$name-db/postgres" "$image" alembic upgrade head
echo "ALTER ROLE visa_api LOGIN PASSWORD '$password'" | sql -U postgres

docker run -d --name "$name-app" --network "$name" --read-only -p 127.0.0.1::8000 \
  -e "DATABASE_URL=postgresql://visa_api:$password@$name-db/postgres" "$image" > /dev/null
address=$(docker port "$name-app" 8000)
answer=$(curl -fsS --retry 30 --retry-delay 1 --retry-all-errors "http://$address/health/ready")
test "$(jq -r .version <<< "$answer")" = "$version"
curl -fsS "http://$address/v1/data-status" | jq -e '.sources | length > 0' > /dev/null

if echo "DELETE FROM sponsors" | sql -U visa_api -d postgres 2> /dev/null; then
  echo "The API's login could change data." >&2
  exit 1
fi
echo "The image works, and its database login can only read."
