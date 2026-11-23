/*
  main.bicep — SPP Monitor on Azure (design v0, NEVER deployed from this repo's CI).

  One resource-group-scoped template composed from modules that mirror
  BigDealHunter's (network, monitoring, keyvault, acr, postgres, storage, openai,
  aca-env, container-apps). BDH split this into data-plane / compute / network /
  aca-env stacks and paid for it: the ACA environment had to be recreated to join
  a VNet, the OAuth callback depended on which stack created the environment, and
  four allowlists drifted. SPP is greenfield, so the VNet, private endpoints and
  the environment are created together in ONE template, and the only split kept is
  the one that cannot be avoided:

    deployCompute = false   data plane only (network, vault, registry, Postgres,
                            blob, OpenAI, ACA environment). Container Apps cannot
                            be created before their images exist in the registry.
    deployCompute = true    adds identity, API, frontend, migrate job, ingest job.

  See infra/azure/README.md for the manual-run sequence. Resource group creation
  is a prerequisite (az group create is NOT part of this template).

  Parameters with secrets are @secure() and have no default value in git.
*/

@description('Environment slug appended to every resource name.')
@allowed(['dev', 'prod'])
param env string

@description('Resource-name prefix. Isolates this deployment from any other stack in the subscription.')
param prefix string = 'spp'

@description('Azure region. West Europe: data residency for Accenture Confidential financials (doc 09 §3).')
param location string = resourceGroup().location

@description('false = data plane only; true = also deploy Container Apps (images must already be in ACR).')
param deployCompute bool = false

// ── Postgres ────────────────────────────────────────────────────────────────
param postgresAdminUser string = 'sppadmin'

@description('Postgres admin password. URL-safe characters only ([A-Za-z0-9_-]), because it is embedded in DATABASE_URL.')
@secure()
param postgresAdminPassword string

// ── Images ──────────────────────────────────────────────────────────────────
@description('Backend image tag. Always a unique tag (sha-<git>), never :latest: ACA compares tag strings and a reused tag creates no revision (BDH lesson).')
param imageTag string = ''
@description('Frontend image tag. Defaults to imageTag.')
param frontendImageTag string = ''

// ── Auth (Easy Auth, Microsoft Entra ID) ────────────────────────────────────
param authEnabled bool = true
param entraTenantId string = subscription().tenantId
@description('Client ID of the Entra app registration (public). Redirect URI = the entraRedirectUri output.')
param entraClientId string = ''
@description('Client secret of the app registration. Written to Key Vault by this template; never stored in git.')
@secure()
param entraClientSecret string = ''
@description('Object IDs of the Entra security groups allowed to sign in.')
param allowedGroupObjectIds array = []
@description('Frontend IP allowlist: [{ name, ipAddressRange, description? }]. Empty = any signed-in user from anywhere.')
param allowedIps array = []
@description('true = environment reachable only from inside the VNet (needs VPN/ExpressRoute). Open decision, doc §10.')
param internalLoadBalancer bool = false

// ── Azure OpenAI ────────────────────────────────────────────────────────────
@description('Deployment name the app addresses.')
param chatDeploymentName string = 'consulta'
@description('Model to deploy. Verify availability with preflight.sh before the first deploy.')
param chatModelName string = 'gpt-6-sol'
param chatModelVersion string = ''
param chatCapacity int = 20
@allowed(['DataZoneStandard', 'GlobalStandard', 'Standard'])
param openAiSkuName string = 'DataZoneStandard'

// ── Ingest ──────────────────────────────────────────────────────────────────
@description('UTC cron for the ingest job; empty = manual. Prod suggestion: daily during close week, idempotent.')
param ingestCron string = ''

// ── Alert emails (ADR-0029, docs/design/09 §14) ─────────────────────────────
@description('true = also create Azure Communication Services Email. Off by default: needs data-owner approval and, for a custom domain, Accenture IT (DNS, SPF, DKIM).')
param deployNotifications bool = false
@allowed(['azure-managed', 'custom-verified'])
param emailDomainMode string = 'azure-managed'
@description('Sending domain (custom-verified only).')
param emailCustomDomain string = ''

// ── Naming ──────────────────────────────────────────────────────────────────
// Key Vault, storage and ACR names are globally unique. The uniqueString suffix is
// derived from the resource group id: stable across redeploys, cannot collide (BDH
// hit VaultAlreadyExists and a misleading AKV10032 because plain names were taken).
var suffix = uniqueString(resourceGroup().id)
var pgName = '${prefix}-pg-${env}'
var kvName = take('${prefix}-kv-${env}-${suffix}', 24)
var acrName = take('acr${prefix}${env}${suffix}', 50)
var storageName = take('st${prefix}${env}${suffix}', 24)
var aoaiName = '${prefix}-aoai-${env}'
var logName = '${prefix}-log-${env}'
var appiName = '${prefix}-appi-${env}'
var acaEnvName = '${prefix}-aca-env-${env}'
var databaseName = 'spp'
var resolvedFrontendTag = empty(frontendImageTag) ? imageTag : frontendImageTag

// ── Modules ─────────────────────────────────────────────────────────────────
module network 'modules/network.bicep' = {
  name: 'network'
  params: { prefix: prefix, env: env, location: location }
}

module monitoring 'modules/monitoring.bicep' = {
  name: 'monitoring'
  params: {
    workspaceName: logName
    appInsightsName: appiName
    location: location
    retentionInDays: env == 'prod' ? 90 : 30
  }
}

module keyVault 'modules/keyvault.bicep' = {
  name: 'keyvault'
  params: {
    kvName: kvName
    location: location
    env: env
    workspaceResourceId: monitoring.outputs.workspaceResourceId
  }
}

module acr 'modules/acr.bicep' = {
  name: 'acr'
  params: { acrName: acrName, location: location, env: env }
}

module postgres 'modules/postgres.bicep' = {
  name: 'postgres'
  params: {
    serverName: pgName
    location: location
    adminUser: postgresAdminUser
    adminPassword: postgresAdminPassword
    env: env
    databaseName: databaseName
    workspaceResourceId: monitoring.outputs.workspaceResourceId
  }
}

module storage 'modules/storage.bicep' = {
  name: 'storage'
  params: {
    accountName: storageName
    location: location
    env: env
    skuName: env == 'prod' ? 'Standard_ZRS' : 'Standard_LRS'
  }
}

module openai 'modules/openai.bicep' = {
  name: 'openai'
  params: {
    accountName: aoaiName
    location: location
    env: env
    chatDeploymentName: chatDeploymentName
    chatModelName: chatModelName
    chatModelVersion: chatModelVersion
    chatCapacity: chatCapacity
    skuName: openAiSkuName
  }
}

// ── Private endpoints: nothing holding financial data has a public address ──
module pePostgres 'modules/private-endpoint.bicep' = {
  name: 'pe-postgres'
  params: {
    name: pgName
    location: location
    subnetId: network.outputs.peSubnetId
    targetResourceId: postgres.outputs.serverId
    groupId: 'postgresqlServer'
    dnsZoneId: network.outputs.postgresDnsZoneId
  }
}

module peBlob 'modules/private-endpoint.bicep' = {
  name: 'pe-blob'
  params: {
    name: storageName
    location: location
    subnetId: network.outputs.peSubnetId
    targetResourceId: storage.outputs.accountId
    groupId: 'blob'
    dnsZoneId: network.outputs.blobDnsZoneId
  }
}

module peOpenAi 'modules/private-endpoint.bicep' = {
  name: 'pe-openai'
  params: {
    name: aoaiName
    location: location
    subnetId: network.outputs.peSubnetId
    targetResourceId: openai.outputs.accountId
    groupId: 'account'
    dnsZoneId: network.outputs.openaiDnsZoneId
  }
}

module peVault 'modules/private-endpoint.bicep' = {
  name: 'pe-vault'
  params: {
    name: kvName
    location: location
    subnetId: network.outputs.peSubnetId
    targetResourceId: keyVault.outputs.kvId
    groupId: 'vault'
    dnsZoneId: network.outputs.keyVaultDnsZoneId
  }
}

// ── Secrets (written through ARM; the vault has no public data plane) ───────
module databaseUrlSecret 'modules/kv-secret.bicep' = {
  name: 'secret-database-url'
  params: {
    kvName: keyVault.outputs.kvName
    secretName: 'database-url'
    secretValue: 'postgresql+psycopg://${postgresAdminUser}:${uriComponent(postgresAdminPassword)}@${postgres.outputs.host}:5432/${databaseName}?sslmode=require'
  }
}

module entraSecret 'modules/kv-secret.bicep' = if (authEnabled && !empty(entraClientSecret)) {
  name: 'secret-entra-client'
  params: {
    kvName: keyVault.outputs.kvName
    secretName: 'entra-client-secret'
    secretValue: entraClientSecret
  }
}

// Resolved HERE (not emitted by a module) so ARM redacts it; see monitoring.bicep.
resource logWs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: logName
  dependsOn: [monitoring]
}

module acaEnv 'modules/aca-env.bicep' = {
  name: 'aca-env'
  params: {
    envName: acaEnvName
    location: location
    logAnalyticsWorkspaceId: monitoring.outputs.workspaceId
    logAnalyticsWorkspaceKey: logWs.listKeys().primarySharedKey
    infrastructureSubnetId: network.outputs.acaSubnetId
    internalLoadBalancer: internalLoadBalancer
    zoneRedundant: false
  }
}

module containerApps 'modules/container-apps.bicep' = if (deployCompute) {
  name: 'container-apps'
  params: {
    env: env
    prefix: prefix
    location: location
    acaEnvId: acaEnv.outputs.envId
    kvName: keyVault.outputs.kvName
    acrName: acr.outputs.acrName
    backendImage: '${acr.outputs.loginServer}/${prefix}-backend:${imageTag}'
    frontendImage: '${acr.outputs.loginServer}/${prefix}-frontend:${resolvedFrontendTag}'
    storageAccountName: storage.outputs.accountName
    storageBlobEndpoint: storage.outputs.blobEndpoint
    azureOpenAiAccountName: openai.outputs.accountName
    azureOpenAiEndpoint: openai.outputs.endpoint
    azureOpenAiDeployment: openai.outputs.chatDeploymentName
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    allowedIps: allowedIps
    authEnabled: authEnabled
    entraTenantId: entraTenantId
    entraClientId: entraClientId
    allowedGroupObjectIds: allowedGroupObjectIds
    ingestCron: ingestCron
  }
  dependsOn: [
    databaseUrlSecret
    entraSecret
    pePostgres
    peBlob
    peOpenAi
    peVault
  ]
}

// ── Outputs: consumed by preflight.sh and the README sequence ───────────────
// ── Alert emails: sender = the app identity (only once compute exists) ──────
module acsEmail 'modules/acs-email.bicep' = if (deployNotifications) {
  name: 'acs-email'
  params: {
    prefix: prefix
    env: env
    domainMode: emailDomainMode
    customDomainName: emailCustomDomain
    senderPrincipalId: containerApps.?outputs.identityPrincipalId ?? ''
  }
}

output acrName string = acr.outputs.acrName
output acrLoginServer string = acr.outputs.loginServer
output kvName string = keyVault.outputs.kvName
output postgresHost string = postgres.outputs.host
output storageAccountName string = storage.outputs.accountName
output storageContainers array = storage.outputs.containerNames
output azureOpenAiAccountName string = openai.outputs.accountName
output azureOpenAiEndpoint string = openai.outputs.endpoint
output azureOpenAiDeployment string = openai.outputs.chatDeploymentName
output acaEnvName string = acaEnv.outputs.envName
output acaEnvDefaultDomain string = acaEnv.outputs.defaultDomain
output appInsightsName string = appiName

// The Entra redirect URI contains the environment's generated domain, so it is
// only known after the data plane deploys. Register it on the app registration
// BEFORE the compute deploy (README step 6).
output frontendUrl string = 'https://${prefix}-fe-${env}.${acaEnv.outputs.defaultDomain}'
output entraRedirectUri string = 'https://${prefix}-fe-${env}.${acaEnv.outputs.defaultDomain}/.auth/login/aad/callback'
output apiFqdn string = containerApps.?outputs.apiFqdn ?? ''
output frontendFqdn string = containerApps.?outputs.frontendFqdn ?? ''
output migrateJobName string = '${prefix}-migrate-${env}'
output ingestJobName string = '${prefix}-ingest-${env}'
output acsEmailEndpoint string = acsEmail.?outputs.endpoint ?? ''
output acsEmailSender string = acsEmail.?outputs.senderAddress ?? ''
output acsEmailDnsRecords object = acsEmail.?outputs.verificationRecords ?? {}
