/*
  container-apps.bicep — identity, role assignments, API app, frontend app,
  ingest job and migrate job.

  Mirrors BDH's modules/container-apps.bicep, minus worker/beat/seed (SPP has no
  queue: Consulta is synchronous and the monthly ingest is a Job) and with:
    - Entra ID Easy Auth on the frontend instead of GitHub OAuth,
    - one user-assigned identity holding AcrPull, Key Vault Secrets User,
      Storage Blob Data Contributor and Cognitive Services OpenAI User
      (no keys anywhere except the Postgres URL and the Entra client secret,
      both Key Vault references),
    - an ingest Job that is Manual by default and Scheduled when ingestCron is set.

  The environment-variable names below are the PROPOSED contract between this
  template and the backend; the code that reads them lands in the migration
  (doc 09 §8). Nothing here is read by today's local-only code.
*/

@allowed(['dev', 'prod'])
param env string
param location string = resourceGroup().location
param prefix string = 'spp'

param acaEnvId string
param kvName string
param acrName string
param backendImage string
param frontendImage string

param storageAccountName string
param storageBlobEndpoint string
param azureOpenAiAccountName string
param azureOpenAiEndpoint string
param azureOpenAiDeployment string
param appInsightsConnectionString string = ''

@description('Name of the Key Vault secret holding the Postgres connection URL (written by main.bicep).')
param databaseUrlSecretName string = 'database-url'

@description('IP allowlist for the public ingress on the frontend. Empty = open to any Entra-authenticated user (dev only). Entries: { name, ipAddressRange, description? }.')
param allowedIps array = []

@description('Easy Auth with Microsoft Entra ID on the frontend. Never deploy false outside local debugging: the API trusts the identity header and is protected by being internal-only.')
param authEnabled bool = true
param entraTenantId string = subscription().tenantId
@description('Client (application) ID of the Entra app registration. Public value.')
param entraClientId string = ''
@description('Name of the Key Vault secret holding the app registration client secret (the NAME, not the value).')
#disable-next-line secure-secrets-in-params
param entraClientSecretKvName string = 'entra-client-secret'
@description('Object IDs of the Entra security groups allowed in. Empty = any user of the tenant (not acceptable for prod: it is every Accenture employee).')
param allowedGroupObjectIds array = []

@description('Cron (UTC) for the ingest job. Empty = Manual trigger only. The job is idempotent: it ingests the newest unprocessed Book1 in book1-raw/ and exits 0 when there is none.')
param ingestCron string = ''
param ingestCommand array = ['python', '-m', 'app.ingest.pipeline', '--from-blob']
param migrateCommand array = ['python', '-m', 'alembic', 'upgrade', 'head']

var apiAppName = '${prefix}-api-${env}'
var feAppName = '${prefix}-fe-${env}'

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: kvName
}
resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: acrName
}
resource sa 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: storageAccountName
}
resource aoai 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = {
  name: azureOpenAiAccountName
}

resource id 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-app-id-${env}'
  location: location
}

// ── Role assignments. Apps depend on these explicitly: without it the first
// revision can start before AcrPull exists and fail the image pull.
resource rAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, id.id, 'AcrPull')
  scope: acr
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d')
    principalId: id.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
resource rKv 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(kv.id, id.id, 'KeyVaultSecretsUser')
  scope: kv
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6')
    principalId: id.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
resource rBlob 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(sa.id, id.id, 'StorageBlobDataContributor')
  scope: sa
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
    principalId: id.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
resource rAoai 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(aoai.id, id.id, 'CognitiveServicesOpenAIUser')
  scope: aoai
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd')
    principalId: id.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

var roleDeps = [rAcrPull, rKv, rBlob, rAoai]

var registries = [{ server: acr.properties.loginServer, identity: id.id }]
var identityBlock = {
  type: 'UserAssigned'
  userAssignedIdentities: { '${id.id}': {} }
}

var backendSecrets = [
  {
    name: 'database-url'
    keyVaultUrl: '${kv.properties.vaultUri}secrets/${databaseUrlSecretName}'
    identity: id.id
  }
]

var backendEnv = concat(
  [
    { name: 'DATABASE_URL', secretRef: 'database-url' }
    { name: 'SPP_REPOSITORY', value: 'postgres' }
    { name: 'SPP_CONVERSATION_STORE', value: 'postgres' }
    { name: 'SPP_CONSULTA_BACKEND', value: 'azure-openai' }
    { name: 'SPP_AUTH_MODE', value: 'easy-auth' }
    // Container filesystems are ephemeral: scratch only, never state.
    { name: 'SPP_DATA_DIR', value: '/tmp/spp' }
    // DefaultAzureCredential picks the user-assigned identity by client id.
    { name: 'AZURE_CLIENT_ID', value: id.properties.clientId }
    { name: 'AZURE_OPENAI_ENDPOINT', value: azureOpenAiEndpoint }
    { name: 'AZURE_OPENAI_DEPLOYMENT', value: azureOpenAiDeployment }
    { name: 'AZURE_STORAGE_BLOB_ENDPOINT', value: storageBlobEndpoint }
    { name: 'SPP_BLOB_CONTAINER_RAW', value: 'book1-raw' }
    { name: 'SPP_BLOB_CONTAINER_LOADS', value: 'loads' }
    { name: 'SPP_BLOB_CONTAINER_REFERENCE', value: 'reference' }
    { name: 'SPP_BLOB_CONTAINER_EXPORTS', value: 'exports' }
  ],
  empty(appInsightsConnectionString) ? [] : [
    { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }
  ]
)

// ── Migrate job: alembic upgrade head. Run BEFORE rolling the apps, and
// compared against the image head by preflight.sh.
resource migrateJob 'Microsoft.App/jobs@2024-03-01' = {
  name: '${prefix}-migrate-${env}'
  location: location
  identity: identityBlock
  properties: {
    environmentId: acaEnvId
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 300
      replicaRetryLimit: 1
      registries: registries
      secrets: backendSecrets
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
    }
    template: {
      containers: [
        {
          name: 'migrate'
          image: backendImage
          command: migrateCommand
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: backendEnv
        }
      ]
    }
  }
  dependsOn: roleDeps
}

// ── Ingest job: Book1 (blob) -> validated fact in Postgres + snapshot in blob.
// Same code path as `make ingest`; only the repository implementation differs.
resource ingestJob 'Microsoft.App/jobs@2024-03-01' = {
  name: '${prefix}-ingest-${env}'
  location: location
  identity: identityBlock
  properties: {
    environmentId: acaEnvId
    configuration: {
      triggerType: empty(ingestCron) ? 'Manual' : 'Schedule'
      replicaTimeout: 900
      replicaRetryLimit: 0
      registries: registries
      secrets: backendSecrets
      manualTriggerConfig: empty(ingestCron) ? { parallelism: 1, replicaCompletionCount: 1 } : null
      scheduleTriggerConfig: empty(ingestCron) ? null : {
        cronExpression: ingestCron
        parallelism: 1
        replicaCompletionCount: 1
      }
    }
    template: {
      containers: [
        {
          name: 'ingest'
          image: backendImage
          command: ingestCommand
          // NFR-02: ingest + 12 views in < 60 s for 13k rows on an M-series laptop.
          resources: { cpu: json('1.0'), memory: '2Gi' }
          env: backendEnv
        }
      ]
    }
  }
  dependsOn: roleDeps
}

// ── API: internal ingress only. The browser never reaches it; the frontend's
// server-side proxy forwards the Easy Auth identity header (ADR-0009).
resource apiApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: apiAppName
  location: location
  identity: identityBlock
  properties: {
    environmentId: acaEnvId
    configuration: {
      ingress: {
        external: false
        targetPort: 8000
        transport: 'auto'
      }
      registries: registries
      secrets: backendSecrets
    }
    template: {
      containers: [
        {
          name: 'api'
          image: backendImage
          // No command override: the image's CMD (uvicorn app.api.main:app) is the
          // single definition of how the API starts.
          resources: env == 'prod'
            ? { cpu: json('1.0'), memory: '2Gi' }
            : { cpu: json('0.5'), memory: '1Gi' }
          env: backendEnv
          probes: [
            {
              type: 'Liveness'
              httpGet: { path: '/health/liveness', port: 8000 }
              periodSeconds: 20
              failureThreshold: 3
            }
            {
              type: 'Readiness'
              httpGet: { path: '/health/readiness', port: 8000 }
              initialDelaySeconds: 5
              periodSeconds: 10
              failureThreshold: 6
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        // The API holds the current load in memory per replica; keep replicas low.
        maxReplicas: env == 'prod' ? 2 : 1
        rules: [
          {
            name: 'http'
            http: { metadata: { concurrentRequests: '30' } }
          }
        ]
      }
    }
  }
  dependsOn: roleDeps
}

var ipRestrictions = [
  for ip in allowedIps: {
    name: ip.name
    ipAddressRange: ip.ipAddressRange
    action: 'Allow'
    description: ip.?description ?? ''
  }
]

var frontendSecrets = authEnabled ? [
  {
    name: 'entra-client-secret'
    keyVaultUrl: '${kv.properties.vaultUri}secrets/${entraClientSecretKvName}'
    identity: id.id
  }
] : []

resource feApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: feAppName
  location: location
  identity: identityBlock
  properties: {
    environmentId: acaEnvId
    configuration: {
      ingress: {
        external: true
        targetPort: 3000
        transport: 'auto'
        ipSecurityRestrictions: empty(ipRestrictions) ? null : ipRestrictions
      }
      registries: registries
      secrets: frontendSecrets
    }
    template: {
      containers: [
        {
          name: 'frontend'
          image: frontendImage
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            // Server-side proxy target (Next route handler /api/*). The image is
            // built with NEXT_PUBLIC_API_BASE_URL empty so the browser only ever
            // talks to its own origin.
            { name: 'INTERNAL_API_URL', value: 'http://${apiAppName}' }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: env == 'prod' ? 2 : 1
      }
    }
  }
  dependsOn: roleDeps
}

resource feAuth 'Microsoft.App/containerApps/authConfigs@2024-03-01' = if (authEnabled) {
  parent: feApp
  name: 'current'
  properties: {
    platform: { enabled: true }
    globalValidation: {
      unauthenticatedClientAction: 'RedirectToLoginPage'
      redirectToProvider: 'azureactivedirectory'
      excludedPaths: [
        '/_next/static/*'
        '/_next/image/*'
        '/favicon.ico'
        '/icon.svg'
        '/apple-icon.png'
      ]
    }
    httpSettings: { requireHttps: true }
    identityProviders: {
      azureActiveDirectory: {
        enabled: true
        registration: {
          // Single-tenant issuer: only users of this tenant can sign in.
          openIdIssuer: '${environment().authentication.loginEndpoint}${entraTenantId}/v2.0'
          clientId: entraClientId
          clientSecretSettingName: 'entra-client-secret'
        }
        validation: {
          allowedAudiences: ['api://${entraClientId}']
          // Authentication is not authorization (BDH lesson: its GitHub app let
          // any GitHub account through until the backend allowlist existed).
          // Restrict to named security groups; empty list = whole tenant.
          defaultAuthorizationPolicy: empty(allowedGroupObjectIds) ? null : {
            allowedPrincipals: { groups: allowedGroupObjectIds }
          }
        }
        login: { disableWWWAuthenticate: false }
      }
    }
  }
}

output apiFqdn string = apiApp.properties.configuration.ingress.fqdn
output frontendFqdn string = feApp.properties.configuration.ingress.fqdn
output identityId string = id.id
output identityClientId string = id.properties.clientId
output identityPrincipalId string = id.properties.principalId
output migrateJobName string = migrateJob.name
output ingestJobName string = ingestJob.name
output apiAppName string = apiApp.name
output frontendAppName string = feApp.name
