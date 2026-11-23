/*
  keyvault.bicep — RBAC-only vault, private endpoint only.

  Differences from BDH's keyvault.bicep:
    - publicNetworkAccess Disabled (BDH left the vault public). Secrets are
      written by main.bicep through ARM (control plane), which is not blocked by
      the data-plane firewall, so no operator ever needs data-plane access from
      a laptop. Reads happen from the Container Apps identity over the PE.
    - Audit logs (AuditEvent) go to Log Analytics.
    - Purge protection stays ON (Accenture subscription policy; irreversible).
*/

param kvName string
param location string = resourceGroup().location

@allowed(['dev', 'prod'])
param env string

param workspaceResourceId string

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: kvName
  location: location
  properties: {
    sku: { family: 'A', name: 'standard' }
    tenantId: subscription().tenantId
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: env == 'prod' ? 90 : 7
    enablePurgeProtection: true
    publicNetworkAccess: 'Disabled'
    networkAcls: {
      defaultAction: 'Deny'
      bypass: 'AzureServices'
    }
  }
}

resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: kv
  properties: {
    workspaceId: workspaceResourceId
    logs: [
      {
        category: 'AuditEvent'
        enabled: true
      }
    ]
  }
}

output kvId string = kv.id
output kvUri string = kv.properties.vaultUri
output kvName string = kv.name
