#!/usr/bin/env bash
# Verify a saved image against a fresh copy of the running staging database.
set -euo pipefail
image=${1:?previous local image ID}
fixture=${2:?deploy-check fixture}
source_db=sreda-cms-staging-postgres-1
work=$(mktemp -d)
network=sreda-rollback-${work##*.}
db=$network-db
cleanup() {
  docker rm -fv "$db" >/dev/null 2>&1 || true
  docker network rm "$network" >/dev/null 2>&1 || true
  rm -rf -- "$work"
}
trap cleanup EXIT
docker inspect --type image "$image" >/dev/null
docker exec "$source_db" sh -ec 'exec pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$work/schema-and-data.dump"
docker network create --internal "$network" >/dev/null
docker run -d --name "$db" --network "$network" --network-alias postgres \
  -e POSTGRES_USER=sreda -e POSTGRES_DB=sreda -e POSTGRES_PASSWORD=deploy-check-only \
  "$(docker inspect -f '{{.Image}}' "$source_db")" >/dev/null
for _ in {1..60}; do
  if docker exec "$db" pg_isready -h 127.0.0.1 -U sreda >/dev/null; then break; fi
  sleep 1
done
docker exec -i "$db" pg_restore --exit-on-error --no-owner --no-acl -U sreda -d sreda < "$work/schema-and-data.dump"
docker run --rm -i --network "$network" --env-file "$fixture" \
  -e POSTGRES_HOST=postgres -e SENTRY_DSN= "$image" python manage.py shell <<'PY'
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import Client
users = get_user_model().objects
admin = users.create_user(username=uuid4().hex, role="admin", is_staff=True)
editor = users.create_user(username=uuid4().hex, role="editor")
client = Client(HTTP_HOST="sreda.sielom.ru", raise_request_exception=False)
client.force_login(admin)
response = client.get("/api/v1/users/", {"usernames": editor.username}, secure=True)
assert response.status_code == 200, response.status_code
assert any(row["username"] == editor.username and row["role"] == "editor" for row in response.json())
print("Rollback image can list editors using an authenticated admin session")
PY
