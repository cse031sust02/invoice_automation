#!/usr/bin/env bash
# Smoke test for the local accounting API. Run after: docker compose up -d accounting-api
# Exits non-zero on the first failed check. Safe to run repeatedly (resets data).
set -euo pipefail

BASE="${ACCOUNTING_API_URL:-http://localhost:8080}"
KEY="${ACCOUNTING_API_KEY:-demo-key-1234}"
HERE="$(cd "$(dirname "$0")" && pwd)"
PASS=0

ok()   { PASS=$((PASS + 1)); echo "  ok   $1"; }
fail() { echo "  FAIL $1"; exit 1; }

# call METHOD PATH [AUTH=yes|no] [BODY] -> sets STATUS and BODY_OUT
call() {
  local method=$1 path=$2 auth=${3:-yes} body=${4:-}
  local args=(-s -o /tmp/smoke_body.$$ -w '%{http_code}' -X "$method" "$BASE$path")
  [[ $auth == yes ]] && args+=(-H "X-API-Key: $KEY")
  [[ -n $body ]] && args+=(-H 'Content-Type: application/json' -d "$body")
  STATUS=$(curl "${args[@]}")
  BODY_OUT=$(cat /tmp/smoke_body.$$)
  rm -f /tmp/smoke_body.$$
}

has() { grep -q -- "$1" <<<"$BODY_OUT"; }

echo "Accounting API smoke test against $BASE"

(cd "$HERE" && sha256sum -c --quiet accounting_api.py.sha256) \
  && ok "accounting_api.py is unchanged (checksum)" || fail "accounting_api.py was modified"

if command -v docker >/dev/null && docker compose ps accounting-api >/dev/null 2>&1; then
  health=$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q accounting-api)" 2>/dev/null || true)
  [[ $health == healthy ]] && ok "container is healthy" || fail "container health is '$health'"
fi

call GET /health no
[[ $STATUS == 200 ]] && has '"status": "ok"' && ok "GET /health without key -> 200" || fail "GET /health -> $STATUS"

call DELETE /invoices
[[ $STATUS == 200 ]] && ok "DELETE /invoices -> 200 (reset)" || fail "DELETE /invoices -> $STATUS"

call GET /partners no
[[ $STATUS == 401 ]] && has UNAUTHORIZED && ok "GET /partners without key -> 401 UNAUTHORIZED" || fail "no key -> $STATUS"

call GET /partners
count=$(grep -o '"partner_code"' <<<"$BODY_OUT" | wc -l)
[[ $STATUS == 200 && $count == 5 ]] && ok "GET /partners -> 5 partners" || fail "partners -> $STATUS, $count"

call GET /tax-codes
[[ $STATUS == 200 ]] && has '"T10"' && has '"T08"' && ok "GET /tax-codes -> T10, T08" || fail "tax-codes -> $STATUS"

SAMPLE='{
  "partner_code": "P-1001", "invoice_number": "YM-2026-0107",
  "issue_date": "2026-01-07", "due_date": "2026-02-28", "currency": "JPY",
  "lines": [
    {"description": "Precision part A-100", "quantity": 120, "unit": "pcs",
     "unit_price": 1250, "amount": 150000, "tax_code": "T10"},
    {"description": "Packing and freight", "quantity": null, "unit": "lot",
     "unit_price": null, "amount": 18000, "tax_code": "T10"}
  ],
  "subtotal": 168000, "tax_amount": 16800, "total_amount": 184800
}'

call POST /invoices yes "$SAMPLE"
[[ $STATUS == 201 ]] && has '"ACC-0001"' && ok "POST /invoices -> 201 ACC-0001" || fail "POST -> $STATUS $BODY_OUT"

call POST /invoices yes "$SAMPLE"
[[ $STATUS == 409 ]] && has DUPLICATE_INVOICE && ok "POST same invoice -> 409 DUPLICATE_INVOICE" || fail "dup -> $STATUS"

call DELETE /invoices
call GET /invoices
[[ $STATUS == 200 ]] && has '"invoices": \[\]' && ok "DELETE /invoices empties the list" || fail "after delete: $BODY_OUT"

echo "All $PASS checks passed."
