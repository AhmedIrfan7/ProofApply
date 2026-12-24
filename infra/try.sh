#!/bin/sh
# Starts the container next to an empty Postgres and checks that it answers.
# Everything is deleted at the end. Usage: infra/try.sh IMAGE
set -eu
image=$1
name=proofapply-try-$$
settings="--env PROOFAPPLY_ORIGIN=https://proofapply.test
  --env PROOFAPPLY_SECRET=only-for-this-short-test-0123456789
  --env PROOFAPPLY_OWNER_DATABASE=postgresql://postgres:test@database/postgres
  --env PROOFAPPLY_DATABASE=postgresql://proofapply_app:test@database/postgres
  --env PROOFAPPLY_APP_PASSWORD=test
  --env GITHUB_CLIENT_ID=nothing --env GITHUB_CLIENT_SECRET=nothing"
locked="--read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges --memory 2g"

end() {
    docker rm --force "$name-app" "$name-database" >/dev/null 2>&1 || true
    docker network rm "$name" >/dev/null 2>&1 || true
}
trap end EXIT INT TERM

docker network create "$name" >/dev/null
docker run --detach --name "$name-database" --network "$name" --network-alias database \
    --env POSTGRES_PASSWORD=test postgres:17-alpine >/dev/null
tries=0
until docker exec "$name-database" pg_isready --quiet --host 127.0.0.1; do
    tries=$((tries + 1))
    [ $tries -lt 30 ] || { echo "Postgres did not start"; exit 1; }
    sleep 1
done

# shellcheck disable=SC2086 # The settings are a list of words.
docker run --rm --network "$name" $settings $locked "$image" database
# shellcheck disable=SC2086
docker run --rm --network "$name" $settings $locked "$image" invites 1 >/dev/null
# shellcheck disable=SC2086
docker run --detach --name "$name-app" --network "$name" --publish 127.0.0.1::8000 $settings $locked \
    "$image" host --host 0.0.0.0 --site /srv/site --model nothing --price 1 1 >/dev/null
address=http://$(docker port "$name-app" 8000)

tries=0
until curl --silent --fail "$address/healthz" >/dev/null; do
    tries=$((tries + 1))
    [ $tries -lt 30 ] || { docker logs "$name-app"; exit 1; }
    sleep 1
done

expect() {
    status=$(curl --silent --output /dev/null --write-out '%{http_code}' --header "Host: $2" "$address$3")
    [ "$status" = "$1" ] || { echo "$3 for $2 gave $status, not $1"; exit 1; }
}
expect 200 proofapply.test /
expect 200 proofapply.test /api/me
expect 401 proofapply.test /api/applications
expect 303 proofapply.test /api/sign-in
expect 400 other.test /
echo "The container works"
