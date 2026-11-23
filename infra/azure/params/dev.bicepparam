/*
  dev.bicepparam — SPP Monitor, dev environment (placeholders only).

  No secrets and no real identifiers in git. Secrets are read from the shell at
  deploy time (set -a; source deploy.env; set +a — deploy.env is untracked) and an
  empty value fails preflight.sh, not the build, so `az bicep build-params` works
  on a clean checkout.

  Order of use: see infra/azure/README.md. NOT deployed from this repository.
*/
using '../main.bicep'

param env = 'dev'
param prefix = readEnvironmentVariable('SPP_PREFIX', 'spp')
param location = readEnvironmentVariable('SPP_LOCATION', 'westeurope')

// Phase switch. First run false (data plane), second run true (after images are pushed).
param deployCompute = toLower(readEnvironmentVariable('SPP_DEPLOY_COMPUTE', 'false')) == 'true'

param postgresAdminUser = readEnvironmentVariable('SPP_POSTGRES_ADMIN_USER', 'sppadmin')
param postgresAdminPassword = readEnvironmentVariable('SPP_POSTGRES_ADMIN_PASSWORD', '')

param imageTag = readEnvironmentVariable('SPP_IMAGE_TAG', '')
param frontendImageTag = readEnvironmentVariable('SPP_FRONTEND_IMAGE_TAG', '')

// Entra ID Easy Auth. Client id is public; the secret is not.
param authEnabled = toLower(readEnvironmentVariable('SPP_AUTH_ENABLED', 'true')) == 'true'
param entraTenantId = readEnvironmentVariable('SPP_ENTRA_TENANT_ID', '00000000-0000-0000-0000-000000000000')
param entraClientId = readEnvironmentVariable('SPP_ENTRA_CLIENT_ID', '')
param entraClientSecret = readEnvironmentVariable('SPP_ENTRA_CLIENT_SECRET', '')
// dev: a small "SPP Monitor - dev users" group. Object IDs, comma-separated.
param allowedGroupObjectIds = empty(readEnvironmentVariable('SPP_ALLOWED_GROUP_IDS', ''))
  ? []
  : split(readEnvironmentVariable('SPP_ALLOWED_GROUP_IDS', ''), ',')

// Placeholder range (RFC 5737 TEST-NET-1): replace with the Accenture egress ranges
// confirmed by cloud governance, or leave [] only for a throwaway sandbox.
param allowedIps = [
  {
    name: 'accenture-egress-placeholder'
    ipAddressRange: '192.0.2.0/24'
    description: 'REPLACE with the corporate egress CIDR(s)'
  }
]
param internalLoadBalancer = false

// Model availability is checked by preflight.sh; names are parameters on purpose.
param chatDeploymentName = 'consulta'
param chatModelName = readEnvironmentVariable('SPP_AOAI_CHAT_MODEL', 'gpt-6-sol')
param chatCapacity = 20
param openAiSkuName = readEnvironmentVariable('SPP_AOAI_SKU', 'DataZoneStandard')

param ingestCron = ''   // dev: manual only
