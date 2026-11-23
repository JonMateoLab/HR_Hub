/*
  prod.bicepparam — SPP Monitor, prod environment (placeholders only).

  Differences from dev: Postgres General Purpose (sku set in modules/postgres.bicep
  by env), ZRS storage, ACR Standard, longer log and soft-delete retention, a
  scheduled (idempotent) ingest during close week, and an allowed-group list that
  must be a real, named security group — never the whole tenant.
*/
using '../main.bicep'

param env = 'prod'
param prefix = readEnvironmentVariable('SPP_PREFIX', 'spp')
param location = readEnvironmentVariable('SPP_LOCATION', 'westeurope')

param deployCompute = toLower(readEnvironmentVariable('SPP_DEPLOY_COMPUTE', 'false')) == 'true'

param postgresAdminUser = readEnvironmentVariable('SPP_POSTGRES_ADMIN_USER', 'sppadmin')
param postgresAdminPassword = readEnvironmentVariable('SPP_POSTGRES_ADMIN_PASSWORD', '')

param imageTag = readEnvironmentVariable('SPP_IMAGE_TAG', '')
param frontendImageTag = readEnvironmentVariable('SPP_FRONTEND_IMAGE_TAG', '')

param authEnabled = true   // not overridable in prod
param entraTenantId = readEnvironmentVariable('SPP_ENTRA_TENANT_ID', '00000000-0000-0000-0000-000000000000')
param entraClientId = readEnvironmentVariable('SPP_ENTRA_CLIENT_ID', '')
param entraClientSecret = readEnvironmentVariable('SPP_ENTRA_CLIENT_SECRET', '')
param allowedGroupObjectIds = empty(readEnvironmentVariable('SPP_ALLOWED_GROUP_IDS', ''))
  ? []
  : split(readEnvironmentVariable('SPP_ALLOWED_GROUP_IDS', ''), ',')

param allowedIps = [
  {
    name: 'accenture-egress-placeholder'
    ipAddressRange: '192.0.2.0/24'
    description: 'REPLACE with the corporate egress CIDR(s)'
  }
]
// Decide with Accenture cloud governance (doc 09 §10). true => VPN/ExpressRoute required.
param internalLoadBalancer = false

param chatDeploymentName = 'consulta'
param chatModelName = readEnvironmentVariable('SPP_AOAI_CHAT_MODEL', 'gpt-6-sol')
param chatCapacity = 30
param openAiSkuName = readEnvironmentVariable('SPP_AOAI_SKU', 'DataZoneStandard')

// 06:00 UTC daily: ingests the newest unprocessed Book1 in book1-raw/, no-op otherwise.
param ingestCron = '0 6 * * *'
