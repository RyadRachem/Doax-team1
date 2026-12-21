#!/usr/bin/env bash
# Smoke test against a running server. Usage: BASE_URL=http://localhost:8000 ./scripts/smoke.sh
set -euo pipefail
BASE_URL="${BASE_URL:-http://localhost:8000}"
cd "$(dirname "$0")/.."
envval() { { grep -E "^$1=" .env 2>/dev/null || true; } | head -1 | cut -d= -f2-; }
EMAIL="${SMOKE_EMAIL:-$(envval FIRST_HR_EMAIL)}"
PASSWORD="${SMOKE_PASSWORD:-$(envval FIRST_HR_PASSWORD)}"
fail() { echo "FAIL: $1"; exit 1; }
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }

[ "$(code "$BASE_URL/health")" = 200 ] || fail "health"
[ "$(code "$BASE_URL/auth/me")" = 401 ] || fail "me without token must be 401"
[ "$(code "$BASE_URL/nope")" = 404 ] || fail "unknown route must be 404"
[ "$(code -X POST "$BASE_URL/auth/login" -H 'Content-Type: application/json' \
  -d '{"email":"x@y.zz","password":"wrong"}')" = 401 ] || fail "bad login must be 401"
[ "$(code "$BASE_URL/docs")" = 200 ] || fail "API docs (/docs) reachable"
[ "$(code "$BASE_URL/openapi.json")" = 200 ] || fail "OpenAPI schema reachable"
[ "$(code -X POST "$BASE_URL/api/internal/candidates/import" -H 'Content-Type: application/json' \
  -d '{}')" = 401 ] || fail "internal API without service key must be 401"
[ "$(code "$BASE_URL/public/postings")" = 200 ] || fail "public postings list"
# CORS preflight for the Frontend, only when an origin is configured
ORIGIN="${SMOKE_ORIGIN:-$(envval CORS_ORIGINS | cut -d, -f1)}"
if [ -n "$ORIGIN" ]; then
  PREFLIGHT=$(curl -s -o /dev/null -D - -X OPTIONS "$BASE_URL/requests" -H "Origin: $ORIGIN" \
    -H 'Access-Control-Request-Method: POST' \
    -H 'Access-Control-Request-Headers: authorization,idempotency-key,x-ai-assisted' | tr -d '\r')
  echo "$PREFLIGHT" | head -1 | grep -q ' 200' || fail "CORS preflight refused for origin $ORIGIN"
  ALLOWED=$(echo "$PREFLIGHT" | { grep -i '^access-control-allow-headers:' || true; } | tr 'A-Z' 'a-z')
  case "$ALLOWED" in *idempotency-key*x-ai-assisted*|*x-ai-assisted*idempotency-key*) ;;
    *) fail "CORS preflight must allow Idempotency-Key and X-AI-Assisted" ;; esac
else
  echo "skip: CORS preflight (no CORS_ORIGINS configured)"
fi

TOKEN=$(curl -s -X POST "$BASE_URL/auth/login" -H 'Content-Type: application/json' \
  -d "{\"email\":\"$EMAIL\",\"password\":\"$PASSWORD\"}" | python -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
AUTH="Authorization: Bearer $TOKEN"
[ "$(code "$BASE_URL/auth/me" -H "$AUTH")" = 200 ] || fail "me with token"
[ "$(code "$BASE_URL/users" -H "$AUTH")" = 200 ] || fail "HR lists users"
[ "$(code "$BASE_URL/audit-logs" -H "$AUTH")" = 200 ] || fail "HR reads the audit log"
[ "$(code "$BASE_URL/notifications/unread-count" -H "$AUTH")" = 200 ] || fail "notifications"
echo "smoke OK"
