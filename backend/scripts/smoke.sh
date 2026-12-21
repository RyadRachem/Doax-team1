#!/usr/bin/env bash
# Smoke test against a running server. Usage: BASE_URL=http://localhost:8000 ./scripts/smoke.sh
set -euo pipefail
BASE_URL="${BASE_URL:-http://localhost:8000}"
cd "$(dirname "$0")/.."
envval() { grep -E "^$1=" .env 2>/dev/null | head -1 | cut -d= -f2-; }
EMAIL="${SMOKE_EMAIL:-$(envval FIRST_HR_EMAIL)}"
PASSWORD="${SMOKE_PASSWORD:-$(envval FIRST_HR_PASSWORD)}"
fail() { echo "FAIL: $1"; exit 1; }
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }

[ "$(code "$BASE_URL/health")" = 200 ] || fail "health"
[ "$(code "$BASE_URL/auth/me")" = 401 ] || fail "me without token must be 401"
[ "$(code "$BASE_URL/nope")" = 404 ] || fail "unknown route must be 404"
[ "$(code -X POST "$BASE_URL/auth/login" -H 'Content-Type: application/json' \
  -d '{"email":"x@y.zz","password":"wrong"}')" = 401 ] || fail "bad login must be 401"

TOKEN=$(curl -s -X POST "$BASE_URL/auth/login" -H 'Content-Type: application/json' \
  -d "{\"email\":\"$EMAIL\",\"password\":\"$PASSWORD\"}" | python -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
AUTH="Authorization: Bearer $TOKEN"
[ "$(code "$BASE_URL/auth/me" -H "$AUTH")" = 200 ] || fail "me with token"
[ "$(code "$BASE_URL/users" -H "$AUTH")" = 200 ] || fail "HR lists users"
echo "smoke OK"
