/*
  storage.bicep — Blob storage for Book1 uploads and derived artefacts.

  Differences from BDH's storage.bicep, all driven by confidentiality:
    - publicNetworkAccess Disabled, networkAcls Deny. BDH left it Enabled because
      its browser PUTs a SAS URL straight to blob; that conflict does not exist
      here. SPP uploads Book1 through the API (5 MB, multipart), and the API
      writes to blob over the private endpoint. Network ACLs are evaluated BEFORE
      SAS, so a public-disabled account with a browser-side SAS would fail; we
      therefore have NO browser-to-blob path and NO CORS rule.
    - allowSharedKeyAccess false, allowBlobPublicAccess false: Entra only.
    - Containers separated by sensitivity (classification in metadata) so a
      retention rule, legal hold or deletion request can target one class.
    - Versioning + 30-day soft delete (BDH reasoning: an overwritten Book1 would
      destroy the bytes a load's sha256 was computed over).
*/

@minLength(3)
@maxLength(24)
param accountName string
param location string = resourceGroup().location

@allowed(['dev', 'prod'])
param env string

@description('Standard_LRS dev; Standard_ZRS prod. Both keep data in West Europe. GRS/GZRS are avoided: the paired region is a second copy of Confidential data.')
@allowed(['Standard_LRS', 'Standard_ZRS'])
param skuName string = 'Standard_LRS'

param costCenter string = 'spp-monitor'

@description('Days before raw/derived blobs move Hot -> Cool.')
param coolAfterDays int = 90

@description('Days after which generated exports are deleted. Exports are re-creatable from the load.')
param exportRetentionDays int = 30

// classification: C3 = contract-level (Book1 rows or a copy of them). C2 = aggregated / derived.
var containers = [
  {
    name: 'book1-raw'
    classification: 'C3-confidential-contract-level'
    contents: 'original Book1.xlsx uploads, immutable by convention (key = sha256)'
  }
  {
    name: 'loads'
    classification: 'C3-confidential-contract-level'
    contents: 'fact.parquet snapshot, manifest.json, dq.json, reconciliation reports per load_id'
  }
  {
    name: 'reference'
    classification: 'C3-confidential-contract-level'
    contents: 'unlocked PRD reference workbook used only for reconciliation'
  }
  {
    name: 'exports'
    classification: 'C2-confidential-aggregated'
    contents: 'generated xlsx exports of views (aggregates)'
  }
]

resource sa 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: accountName
  location: location
  sku: { name: skuName }
  kind: 'StorageV2'
  tags: {
    product: costCenter
    'cost-center': costCenter
    env: env
    classification: 'accenture-confidential'
  }
  properties: {
    accessTier: 'Hot'
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    defaultToOAuthAuthentication: true
    publicNetworkAccess: 'Disabled'
    networkAcls: {
      defaultAction: 'Deny'
      bypass: 'AzureServices'
    }
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: sa
  name: 'default'
  properties: {
    isVersioningEnabled: true
    deleteRetentionPolicy: {
      enabled: true
      days: 30
    }
    containerDeleteRetentionPolicy: {
      enabled: true
      days: 30
    }
  }
}

resource cs 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = [
  for c in containers: {
    parent: blobService
    name: c.name
    properties: {
      publicAccess: 'None'
      metadata: {
        classification: c.classification
        contents: c.contents
      }
    }
  }
]

resource lifecycle 'Microsoft.Storage/storageAccounts/managementPolicies@2023-05-01' = {
  parent: sa
  name: 'default'
  properties: {
    policy: {
      rules: [
        {
          name: 'cool-raw-and-loads'
          enabled: true
          type: 'Lifecycle'
          definition: {
            filters: {
              blobTypes: ['blockBlob']
              prefixMatch: ['book1-raw/', 'loads/']
            }
            actions: {
              baseBlob: {
                tierToCool: { daysAfterModificationGreaterThan: coolAfterDays }
              }
            }
          }
        }
        {
          name: 'delete-old-exports'
          enabled: true
          type: 'Lifecycle'
          definition: {
            filters: {
              blobTypes: ['blockBlob']
              prefixMatch: ['exports/']
            }
            actions: {
              baseBlob: {
                delete: { daysAfterModificationGreaterThan: exportRetentionDays }
              }
            }
          }
        }
      ]
    }
  }
}

output accountId string = sa.id
output accountName string = sa.name
output blobEndpoint string = sa.properties.primaryEndpoints.blob
output containerNames array = [for c in containers: c.name]
