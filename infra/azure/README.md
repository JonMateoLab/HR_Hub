# infra/azure — SPP Monitor on Azure (design v0)

> **Status: design only. Nothing in this directory has ever been deployed, and no
> agent or CI job may deploy it.** The commands below are the *manual-run sequence*
> for a human with an approved subscription. They are documented, not executed.
> Architecture, rationale, costs and risks: `docs/design/09-AZURE-ARCHITECTURE.md`.

Target architecture is BigDealHunter's (`~/Desktop/Song/Solutions/BigDealHunter/platform/infra/azure`),
with deliberate differences (Entra instead of GitHub, one template instead of four,
no public blob, no key-based auth to OpenAI or Storage). Region: **West Europe**.

## Layout

```
main.bicep                  one template, resource-group scope; deployCompute switch
modules/
  network.bicep             VNet, aca-subnet (delegated), pe-subnet, 4 private DNS zones
  private-endpoint.bicep    one PE + DNS zone group (called for postgres, blob, openai, vault)
  monitoring.bicep          Log Analytics + workspace-based App Insights
  keyvault.bicep            RBAC, purge protection, public access Disabled, audit logs
  kv-secret.bicep           writes a secret through ARM (no data-plane access needed)
  acr.bicep                 registry (Basic dev / Standard prod), managed-identity pull
  postgres.bicep            Flexible Server 16, public access Disabled, backup, diag logs
  storage.bicep             4 containers by sensitivity, versioning, soft delete, no CORS
  openai.bicep              dedicated account, local auth disabled, one chat deployment
  acs-email.bicep           Azure Communication Services Email for alert emails (off: deployNotifications=false; ADR-0029, 09 §14)
  aca-env.bicep             VNet-integrated, workload-profiles Container Apps environment
  container-apps.bicep      identity + roles, api, frontend (Easy Auth/Entra), migrate + ingest jobs
params/dev.bicepparam       placeholders; secrets come from the shell environment
params/prod.bicepparam
preflight.sh                read-only checks incl. deployed image vs main and migration head vs image
deploy.env.example          copy to deploy.env (git-ignored)
```

## Why two runs of the same template

Container Apps cannot be created before their images exist in the registry, and the
registry is created by the same template. `deployCompute=false` provisions the data
plane; after images are pushed, `deployCompute=true` adds identity, API, frontend and
jobs. Everything else (VNet, private endpoints, environment) is created once, up front,
which avoids BDH's "rebuild the environment to join a VNet" detour.

## Prerequisites (human, before anything is run)

1. Subscription, resource-group naming, tags and Azure Policy exceptions confirmed with
   Accenture cloud governance. Confirm Azure OpenAI access and the chosen model's
   quota in West Europe on `DataZoneStandard`.
2. Decision on ingress (doc 09 section 10): public ingress + Entra + IP allowlist, or
   internal-only behind VPN/ExpressRoute (`internalLoadBalancer`).
3. Entra: a **single-tenant** app registration "SPP Monitor (dev|prod)" with
   `groupMembershipClaims = SecurityGroup`, a security group of permitted users, and a
   client secret. The redirect URI is not known until step 5.
4. Local tools: `az` with Bicep, `git`, `python3`. `az bicep install` if needed.

## Sequence (do not run unattended)

```bash
cd platform
cp infra/azure/deploy.env.example infra/azure/deploy.env   # fill in; never commit
set -a; source infra/azure/deploy.env; set +a

# 1. Static validation — offline, no Azure session
az bicep build --file infra/azure/main.bicep --stdout >/dev/null
az bicep build-params --file infra/azure/params/dev.bicepparam --stdout >/dev/null
SPP_PREFLIGHT_OFFLINE=1 ./infra/azure/preflight.sh dev

# 2. Sign in (human) and run the full preflight (model availability, topology)
az login && az account set --subscription "<subscription-name-or-id>"
./infra/azure/preflight.sh dev

# 3. Resource group (once). Region = data residency decision.
az group create -n rg-spp-dev -l westeurope --tags product=spp-monitor classification=accenture-confidential env=dev

# 4. Data plane (SPP_DEPLOY_COMPUTE=false). Review the what-if before applying.
az deployment group what-if -g rg-spp-dev -f infra/azure/main.bicep -p infra/azure/params/dev.bicepparam
az deployment group create  -g rg-spp-dev -f infra/azure/main.bicep -p infra/azure/params/dev.bicepparam -n spp-data-plane
az deployment group show -g rg-spp-dev -n spp-data-plane --query properties.outputs

# 5. Register the redirect URI printed as `entraRedirectUri` on the Entra app registration
#    (https://spp-fe-dev.<generated-domain>/.auth/login/aad/callback). It contains the
#    environment's generated domain, so it cannot be known earlier.

# 6. Build and push images with a UNIQUE tag (never :latest). NEXT_PUBLIC_API_BASE_URL is
#    empty so the browser only talks to its own origin; the frontend proxies /api/* to the
#    internal API and forwards the Easy Auth identity header.
export SPP_IMAGE_TAG="sha-$(git rev-parse --short HEAD)"
ACR=$(az deployment group show -g rg-spp-dev -n spp-data-plane --query properties.outputs.acrName.value -o tsv)
az acr build --registry "$ACR" --image spp-backend:$SPP_IMAGE_TAG  --file backend/Dockerfile backend/
az acr build --registry "$ACR" --image spp-frontend:$SPP_IMAGE_TAG --build-arg NEXT_PUBLIC_API_BASE_URL="" frontend/

# 7. Compute (SPP_DEPLOY_COMPUTE=true): identity, roles, api, frontend, migrate + ingest jobs
export SPP_DEPLOY_COMPUTE=true
az deployment group create -g rg-spp-dev -f infra/azure/main.bicep -p infra/azure/params/dev.bicepparam -n spp-compute

# 8. Migrate BEFORE trusting the API. Run it twice: the second run must print no
#    "Running upgrade" line (a rolled-back migration would print it again).
az containerapp job start -g rg-spp-dev -n spp-migrate-dev
az containerapp job execution list -g rg-spp-dev -n spp-migrate-dev -o table

# 9. Preflight again: images vs main, schema vs image, access control
./infra/azure/preflight.sh dev

# 10. First data: sign in at the frontend URL, upload Book1 (POST /api/loads), then
az containerapp job start -g rg-spp-dev -n spp-ingest-dev
```

## Routine loop (each change)

| You changed | Build | Migrate | Redeploy |
|---|---|---|---|
| Backend, no schema change | backend | no | compute |
| Backend + Alembic revision | backend | **yes, before apps roll** | compute |
| Frontend only | frontend | no | compute |
| Bicep only | no | no | compute |

Always pass a new `SPP_IMAGE_TAG`; ACA compares tag strings and a reused tag creates no
revision. `preflight.sh` fails when an image is behind its build context on `main`, and
when the live `alembic_version` differs from the head baked into the serving image.

## Rollback

* App: `az containerapp revision activate` the previous revision (images are immutable by tag).
* Schema: forward-only (expand/contract). A destructive migration needs a restore point:
  Postgres PITR (7 days dev / 14 prod) to a *new* server, then repoint the secret.
* Never delete the Key Vault to "start over": purge protection makes the name unusable
  for the retention period.

## Not in this template (see doc 09 section 12, "Not now")

Front Door/WAF, custom domain, alerts and action groups, Postgres HA and read replicas,
Entra-only Postgres auth, Defender plans, CI/CD workflows, and a prod subscription split.
