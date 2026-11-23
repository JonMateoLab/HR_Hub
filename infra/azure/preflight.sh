#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# preflight.sh — check the things that make a deploy fail slowly, or produce a
# healthy-looking deployment that does not work. READ-ONLY: provisions nothing,
# changes nothing, and never calls `az login`.
#
#   set -a; source infra/azure/deploy.env; set +a
#   ./infra/azure/preflight.sh [dev|prod]
#
# Pattern inherited from BigDealHunter's preflight.sh. Two of its lessons are
# first-class here:
#   1. "Deployed image lagged main": every running image is compared with the git
#      history of its own build context, not with HEAD (a docs-only commit must
#      not turn the gate red).
#   2. "Unapplied migration": container health, readiness and a green preflight
#      were all true while the database was one migration behind the image
#      (BDH BLOCKER-10, 2026-10-01). The live alembic_version is compared with the
#      alembic head baked into the image that is actually serving requests.
# ---------------------------------------------------------------------------
set -uo pipefail

TARGET_ENV="${1:-${SPP_ENV:-dev}}"
PREFIX="${SPP_PREFIX:-spp}"
LOCATION="${SPP_LOCATION:-westeurope}"
RG="${RESOURCE_GROUP:-rg-${PREFIX}-${TARGET_ENV}}"
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
OFFLINE="${SPP_PREFLIGHT_OFFLINE:-0}"

fail=0; warn=0
ok()   { printf '  \033[32mOK\033[0m    %s\n' "$1"; }
bad()  { printf '  \033[31mFAIL\033[0m  %s\n' "$1"; fail=$((fail+1)); }
note() { printf '  \033[33mWARN\033[0m  %s\n' "$1"; warn=$((warn+1)); }

echo "Preflight — env=$TARGET_ENV prefix=$PREFIX rg=$RG location=$LOCATION"
echo

# ── Tooling and templates (no Azure session needed) ─────────────────────────
echo "Tooling and templates"
command -v az >/dev/null 2>&1 && ok "az CLI present" || bad "az CLI not on PATH"
if [[ -f "$HOME/.azure/bin/bicep" ]] || command -v bicep >/dev/null 2>&1; then
  ok "bicep present"
else
  note "bicep not found — run: az bicep install"
fi
if az bicep build --file "$HERE/main.bicep" --stdout >/dev/null 2>&1; then
  ok "main.bicep compiles"
else
  bad "main.bicep does not compile — run: az bicep build --file infra/azure/main.bicep"
fi
for _e in dev prod; do
  if az bicep build-params --file "$HERE/params/$_e.bicepparam" --stdout >/dev/null 2>&1; then
    ok "params/$_e.bicepparam binds to main.bicep"
  else
    bad "params/$_e.bicepparam does not bind"
  fi
done

# Secrets and identifiers the deploy will need. Presence only; values are never printed.
_need() { [[ -n "${!1:-}" ]] && ok "$1 is set" || note "$1 is empty — required for the $2"; }
_need SPP_POSTGRES_ADMIN_PASSWORD "data-plane deploy"
if [[ -n "${SPP_POSTGRES_ADMIN_PASSWORD:-}" && ! "${SPP_POSTGRES_ADMIN_PASSWORD}" =~ ^[A-Za-z0-9_-]{24,}$ ]]; then
  bad "SPP_POSTGRES_ADMIN_PASSWORD must be >=24 chars of [A-Za-z0-9_-] (it is embedded in DATABASE_URL)"
fi
if [[ "${SPP_AUTH_ENABLED:-true}" == "true" ]]; then
  _need SPP_ENTRA_CLIENT_ID "compute deploy (Entra Easy Auth)"
  _need SPP_ENTRA_CLIENT_SECRET "compute deploy (Entra Easy Auth)"
  if [[ "${TARGET_ENV}" == "prod" && -z "${SPP_ALLOWED_GROUP_IDS:-}" ]]; then
    bad "prod with SPP_ALLOWED_GROUP_IDS empty would admit every user of the tenant"
  fi
else
  [[ "$TARGET_ENV" == "prod" ]] && bad "SPP_AUTH_ENABLED=false in prod: the API trusts the identity header" \
                                || note "auth disabled — the app is open to anyone who can reach it"
fi
if [[ "${SPP_DEPLOY_COMPUTE:-false}" == "true" && ( -z "${SPP_IMAGE_TAG:-}" || "${SPP_IMAGE_TAG}" == "latest" ) ]]; then
  bad "SPP_IMAGE_TAG must be a unique tag (sha-<git>), not empty or 'latest': ACA creates no revision for a reused tag"
fi
echo

# ── Migration inputs from git (no Azure session needed) ─────────────────────
echo "Migrations in the repository"
_mig_dir="backend/alembic/versions"
if [[ -d "$REPO/$_mig_dir" ]]; then
  _n=$(find "$REPO/$_mig_dir" -name '*.py' ! -name '__init__.py' | wc -l | tr -d ' ')
  ok "$_n alembic revision file(s) in $_mig_dir"
else
  note "no $_mig_dir yet — Alembic lands with the Postgres repository (doc 09 §8); the schema check below will report CANNOT_DETERMINE until then"
fi
if [[ -f "$REPO/backend/scripts/check_schema_drift.py" ]]; then
  ok "backend/scripts/check_schema_drift.py present (used by the in-VNet schema check)"
else
  note "backend/scripts/check_schema_drift.py missing — the live schema check cannot run (doc 09 §8)"
fi
echo

if [[ "$OFFLINE" == "1" ]]; then
  note "SPP_PREFLIGHT_OFFLINE=1 — every check that needs an Azure session was skipped"
  printf '\nResult: %d failure(s), %d warning(s)\n' "$fail" "$warn"
  [[ $fail -gt 0 ]] && exit 1 || exit 0
fi

# ── Azure session ───────────────────────────────────────────────────────────
echo "Azure session"
if ACCT=$(az account show --query name -o tsv 2>/dev/null); then
  ok "signed in to subscription: $ACCT"
else
  bad "not signed in — run: az login   (preflight never logs in for you)"
  printf '\nResult: %d failure(s), %d warning(s)\n' "$fail" "$warn"
  exit 1
fi
echo

# ── Model availability (before the account exists) and deployments (after) ──
CHAT_MODEL="${SPP_AOAI_CHAT_MODEL:-gpt-6-sol}"
SKU="${SPP_AOAI_SKU:-DataZoneStandard}"
AOAI="${PREFIX}-aoai-${TARGET_ENV}"
echo "Azure OpenAI"
if az cognitiveservices account show -g "$RG" -n "$AOAI" >/dev/null 2>&1; then
  _dep=$(az cognitiveservices account deployment list -g "$RG" -n "$AOAI" -o json 2>/dev/null || echo '[]')
  _v=$(printf '%s' "$_dep" | python3 -c "
import json,sys
try: rows=json.load(sys.stdin)
except Exception: print('ERR'); raise SystemExit
m=[r for r in rows if r.get('name')=='consulta']
if not m: print('MISSING'); raise SystemExit
p=m[0].get('properties') or {}
print('OK:'+str((p.get('model') or {}).get('name'))+':'+str(p.get('provisioningState')))
" 2>/dev/null)
  case "$_v" in
    OK:*:Succeeded) ok "deployment 'consulta' present (${_v#OK:})" ;;
    OK:*)           bad "deployment 'consulta' exists but is not Succeeded (${_v#OK:})" ;;
    MISSING)        bad "no deployment named 'consulta' on $AOAI — the app addresses it BY NAME" ;;
    *)              note "could not read deployments on $AOAI" ;;
  esac
else
  if _models=$(az cognitiveservices model list --location "$LOCATION" -o json 2>/dev/null); then
    _p=$(printf '%s' "$_models" | python3 -c "
import json,sys
want=sys.argv[1]; sku=sys.argv[2]
try: rows=json.load(sys.stdin)
except Exception: print('ERR'); raise SystemExit
skus=set(); seen=False
for r in rows:
    mo=r.get('model') or {}
    if mo.get('name')==want:
        seen=True
        for s in (mo.get('skus') or []): skus.add(s.get('name'))
print('MISSING' if not seen else ('OK' if sku in skus else 'NO_SKU:'+','.join(sorted(x for x in skus if x))))
" "$CHAT_MODEL" "$SKU" 2>/dev/null)
    case "$_p" in
      OK)       ok "$CHAT_MODEL offered in $LOCATION on $SKU" ;;
      MISSING)  bad "$CHAT_MODEL NOT available in $LOCATION — set SPP_AOAI_CHAT_MODEL" ;;
      NO_SKU:*) bad "$CHAT_MODEL exists but not on $SKU (offered: ${_p#NO_SKU:})" ;;
      *)        note "could not determine availability for $CHAT_MODEL" ;;
    esac
  else
    note "could not list models (needs Cognitive Services read on the subscription)"
  fi
fi
echo

# ── Resource group exists? Everything below inspects live resources ─────────
if ! az group show -n "$RG" >/dev/null 2>&1; then
  note "resource group $RG does not exist yet — live topology checks skipped (expected before the first deploy)"
  printf '\nResult: %d failure(s), %d warning(s)\n' "$fail" "$warn"
  [[ $fail -gt 0 ]] && echo "Fix the failures before deploying." && exit 1
  exit 0
fi

# ── Data residency ──────────────────────────────────────────────────────────
echo "Data residency (West Europe only; no cross-region copy)"
_off=$(az resource list -g "$RG" --query "[?location!='$LOCATION' && location!='global'].[name,location]" -o tsv 2>/dev/null || true)
[[ -z "$_off" ]] && ok "every resource in $RG is in $LOCATION (or global DNS)" \
                 || bad "resources outside $LOCATION: $(echo "$_off" | tr '\n' ';')"
echo

# ── Confidentiality controls: assert the LIVE state, never infer from source ─
echo "Network and identity controls"
KV="${SPP_KV_NAME:-$(az keyvault list -g "$RG" --query "[0].name" -o tsv 2>/dev/null)}"
PG="${PREFIX}-pg-${TARGET_ENV}"
SA=$(az storage account list -g "$RG" --query "[0].name" -o tsv 2>/dev/null)

_pga=$(az postgres flexible-server show -g "$RG" -n "$PG" --query "network.publicNetworkAccess" -o tsv 2>/dev/null || true)
case "$_pga" in
  Disabled) ok "Postgres publicNetworkAccess=Disabled" ;;
  "")       note "Postgres $PG not found" ;;
  *)        bad "Postgres publicNetworkAccess=$_pga (must be Disabled: Accenture Confidential)" ;;
esac
if [[ -n "$SA" ]]; then
  _s=$(az storage account show -g "$RG" -n "$SA" \
        --query "[publicNetworkAccess,allowBlobPublicAccess,allowSharedKeyAccess,networkRuleSet.defaultAction]" -o tsv 2>/dev/null | tr '\n' ' ')
  [[ "$_s" == "Disabled False False Deny " ]] && ok "storage $SA: public network off, no anonymous blob, no shared key, default Deny" \
                                              || bad "storage $SA controls not as designed (publicNetworkAccess allowBlobPublicAccess allowSharedKeyAccess defaultAction = $_s)"
  _cors=$(az storage cors list --account-name "$SA" --services b --auth-mode login -o tsv 2>/dev/null | wc -l | tr -d ' ')
  [[ "$_cors" == "0" ]] && ok "storage has no CORS rule (no browser-to-blob path)" || note "storage CORS rules present or unreadable from here ($_cors)"
else
  note "no storage account in $RG yet"
fi
if [[ -n "$KV" ]]; then
  _kvp=$(az keyvault show -n "$KV" --query "properties.publicNetworkAccess" -o tsv 2>/dev/null || true)
  [[ "$_kvp" == "Disabled" ]] && ok "Key Vault $KV publicNetworkAccess=Disabled" || bad "Key Vault $KV publicNetworkAccess=${_kvp:-unknown}"
  _pp=$(az keyvault show -n "$KV" --query "properties.enablePurgeProtection" -o tsv 2>/dev/null || true)
  [[ "$_pp" == "true" ]] && ok "Key Vault purge protection on" || bad "Key Vault purge protection is not on"
else
  note "no Key Vault in $RG yet"
fi
_oa=$(az cognitiveservices account show -g "$RG" -n "$AOAI" --query "[properties.publicNetworkAccess,properties.disableLocalAuth]" -o tsv 2>/dev/null | tr '\n' ' ')
[[ -z "$_oa" ]] && note "Azure OpenAI $AOAI not found" || {
  [[ "$_oa" == "Disabled true " ]] && ok "Azure OpenAI: public network off, local (key) auth disabled" \
                                   || bad "Azure OpenAI controls not as designed (publicNetworkAccess disableLocalAuth = $_oa)"; }

# One private endpoint per service holding data.
for _n in "$PG" "$AOAI" ${KV:+"$KV"} ${SA:+"$SA"}; do
  _c=$(az network private-endpoint list -g "$RG" --query "[?contains(name,'$_n')] | length(@)" -o tsv 2>/dev/null || echo 0)
  [[ "${_c:-0}" -gt 0 ]] && ok "private endpoint present for $_n" || bad "no private endpoint for $_n"
done
echo

# ── Frontend auth + API exposure (only once compute exists) ─────────────────
FE="${PREFIX}-fe-${TARGET_ENV}"; API="${PREFIX}-api-${TARGET_ENV}"
if az containerapp show -n "$FE" -g "$RG" >/dev/null 2>&1; then
  echo "Access control"
  _auth=$(az containerapp auth show -n "$FE" -g "$RG" --query "[platform.enabled,globalValidation.unauthenticatedClientAction,identityProviders.azureActiveDirectory.enabled]" -o tsv 2>/dev/null | tr '\n' ' ')
  [[ "$_auth" == "True RedirectToLoginPage True " ]] && ok "$FE: Easy Auth on, Entra provider, unauthenticated -> login" \
                                                    || bad "$FE Easy Auth not as designed ($_auth)"
  _ext=$(az containerapp show -n "$API" -g "$RG" --query "properties.configuration.ingress.external" -o tsv 2>/dev/null || true)
  [[ "$_ext" == "false" ]] && ok "$API ingress is internal-only (it trusts X-MS-CLIENT-PRINCIPAL-NAME)" \
                           || bad "$API ingress external=$_ext — the identity header could be spoofed"
  if [[ -n "${SPP_ENTRA_CLIENT_ID:-}" ]]; then
    _dom=$(az containerapp env show -g "$RG" -n "${PREFIX}-aca-env-${TARGET_ENV}" --query properties.defaultDomain -o tsv 2>/dev/null || true)
    _want="https://${FE}.${_dom}/.auth/login/aad/callback"
    _uris=$(az ad app show --id "$SPP_ENTRA_CLIENT_ID" --query "web.redirectUris" -o tsv 2>/dev/null || true)
    if [[ -z "$_uris" ]]; then note "could not read the app registration (Graph permission?) — verify redirect URI $_want by hand"
    elif grep -qxF "$_want" <<<"$_uris"; then ok "Entra redirect URI registered ($_want)"
    else bad "Entra app registration lacks redirect URI $_want — login will fail at the redirect"; fi
  fi
  echo
fi

# ── Deployed code versus main ───────────────────────────────────────────────
echo "Deployed code versus main"
_head=$(git -C "$REPO" rev-parse --short=7 HEAD 2>/dev/null || echo "")
if [[ -z "$_head" ]]; then
  note "not a git checkout — cannot compare deployed images to a branch head"
else
  for _app in "$API" "$FE" "${PREFIX}-migrate-${TARGET_ENV}" "${PREFIX}-ingest-${TARGET_ENV}"; do
    _kind=containerapp; [[ "$_app" == *-migrate-* || "$_app" == *-ingest-* ]] && _kind="containerapp job"
    _img=$(az $_kind show -n "$_app" -g "$RG" --query "properties.template.containers[0].image" -o tsv 2>/dev/null || true)
    [[ -z "$_img" ]] && continue
    _tag="${_img##*:}"
    _ctx=backend; [[ "$_app" == *-fe-* ]] && _ctx=frontend
    if [[ "$_tag" == "sha-$_head" ]]; then ok "$_app on sha-$_head"
    elif ! git -C "$REPO" cat-file -e "${_tag#sha-}^{commit}" 2>/dev/null; then
      bad "$_app runs $_tag, which is not a commit in this checkout — cannot verify"
    else
      _c=$(git -C "$REPO" rev-list --count "${_tag#sha-}..HEAD" -- "$_ctx" 2>/dev/null || echo "?")
      if [[ "$_c" == "0" ]]; then ok "$_app on $_tag — $_ctx/ unchanged since"
      else bad "$_app runs $_tag but $_ctx/ has $_c commit(s) since (main at sha-$_head): rebuild and redeploy"; fi
    fi
    # New migrations in main that the deployed image does not contain.
    if [[ "$_ctx" == "backend" && "$_tag" == sha-* ]] && git -C "$REPO" cat-file -e "${_tag#sha-}^{commit}" 2>/dev/null; then
      _m=$(git -C "$REPO" diff --name-only "${_tag#sha-}..HEAD" -- "$_mig_dir" 2>/dev/null | wc -l | tr -d ' ')
      [[ "${_m:-0}" -gt 0 ]] && note "$_app image predates $_m migration file change(s) on main: build -> run migrate -> then roll the apps"
    fi
  done
fi
echo

# ── Live schema versus the image that is serving requests ───────────────────
echo "Live schema versus deployed image"
# Postgres is private-endpoint only, so a laptop cannot read alembic_version. The
# migrate job already lives in the VNet and has DATABASE_URL, so it is borrowed as
# the execution host with a --command override on the API's OWN image: the question
# is "does the database match the code that is answering requests", not "does it
# match main".
#
# CLI facts inherited from BDH (cost them a run each):
#  - `az containerapp job start --command` also requires --image.
#  - a --command override REPLACES the container spec and loses its env, so
#    DATABASE_URL must be re-declared against the job's still-attached secret.
#  - verdict is read from a marker line in the logs, never from job status: a job
#    can fail for unrelated reasons (script absent from an old image) and that must
#    read "cannot verify", not "drift" and not "agreement".
if [[ "${SPP_PREFLIGHT_SKIP_SCHEMA:-0}" == "1" ]]; then
  note "schema check skipped by SPP_PREFLIGHT_SKIP_SCHEMA=1 — live schema NOT verified"
else
  _api_img=$(az containerapp show -n "$API" -g "$RG" --query "properties.template.containers[0].image" -o tsv 2>/dev/null || true)
  _ws=$(az monitor log-analytics workspace list -g "$RG" --query "[0].customerId" -o tsv 2>/dev/null || true)
  if [[ -z "$_api_img" ]]; then
    note "API not deployed yet — nothing to compare the schema against (expected before the compute run)"
  elif [[ -z "$_ws" ]]; then
    bad "no Log Analytics workspace in $RG — the job verdict is unreadable, live schema NOT verified"
  else
    _exec=$(az containerapp job start -n "${PREFIX}-migrate-${TARGET_ENV}" -g "$RG" \
      --image "$_api_img" --command python scripts/check_schema_drift.py \
      --env-vars "DATABASE_URL=secretref:database-url" \
      --query name -o tsv 2>/dev/null | tail -1 || true)
    if [[ -z "$_exec" || "$_exec" == ERROR* ]]; then
      bad "could not start the schema check job — live schema NOT verified"
    else
      _st=""
      for _i in $(seq 1 20); do
        _st=$(az containerapp job execution show -n "${PREFIX}-migrate-${TARGET_ENV}" -g "$RG" \
          --job-execution-name "$_exec" --query "properties.status" -o tsv 2>/dev/null || true)
        case "$_st" in Succeeded|Failed|Degraded) break;; esac
        sleep 10
      done
      _line=$(az monitor log-analytics query -w "$_ws" --analytics-query \
        "ContainerAppConsoleLogs_CL | where ContainerGroupName_s startswith '${_exec}' | where Log_s has 'SCHEMA_DRIFT_CHECK:' | project Log_s | take 1" \
        -o tsv 2>/dev/null | head -1 | sed 's/[[:space:]]*PrimaryResult[[:space:]]*$//' || true)
      case "$_line" in
        *"SCHEMA_DRIFT_CHECK: OK"*)    ok "live schema matches ${_api_img##*:} (${_line#*SCHEMA_DRIFT_CHECK: OK })" ;;
        *"SCHEMA_DRIFT_CHECK: DRIFT"*) bad "SCHEMA DRIFT — ${_line#*SCHEMA_DRIFT_CHECK: DRIFT }"
                                       printf '        run: az containerapp job start -n %s-migrate-%s -g %s\n' "$PREFIX" "$TARGET_ENV" "$RG" ;;
        *"SCHEMA_DRIFT_CHECK: CANNOT_DETERMINE"*) bad "schema check ran and could not conclude — ${_line#*SCHEMA_DRIFT_CHECK: CANNOT_DETERMINE }" ;;
        *) bad "no verdict from the schema check (job=$_st) — live schema NOT verified; if ${_api_img##*:} predates scripts/check_schema_drift.py, rebuild first" ;;
      esac
    fi
  fi
fi
echo

printf 'Result: %d failure(s), %d warning(s)\n' "$fail" "$warn"
[[ $fail -gt 0 ]] && echo "Fix the failures before deploying." && exit 1
exit 0
