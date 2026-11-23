/*
  postgres.bicep — PostgreSQL Flexible Server 16, private endpoint only.

  Same approach as BDH (modules/postgres.bicep): publicNetworkAccess Disabled and
  a private endpoint, NOT VNet delegation. The connectivity method of a flexible
  server cannot change after creation when delegated; a private endpoint can be
  added or removed without a new server.

  Holds: the fact table per load, loads/manifest/dq, missing_rev_tracking and the
  Consulta conversation/turn tables (see docs/design/09-AZURE-ARCHITECTURE.md §5).
  Single database, no extensions required in v0.

  BDH note worth keeping: its create payload is deliberately minimal because an
  over-specified payload was once rejected on 2024-08-01 with an opaque
  InvalidParameterValue. `backup` below is the only addition; if ARM rejects it,
  delete that block and set retention afterwards:
    az postgres flexible-server update -g <rg> -n <server> --backup-retention 14
*/

param serverName string
param location string = resourceGroup().location
param adminUser string

@secure()
param adminPassword string

@allowed(['dev', 'prod'])
param env string

param databaseName string = 'spp'

@description('Storage in GB. The dataset is ~13k rows x 95 columns per monthly load; 32 GB is the platform minimum and ample.')
param storageSizeGB int = 32

param workspaceResourceId string

resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: serverName
  location: location
  sku: {
    name: env == 'prod' ? 'Standard_D2ds_v5' : 'Standard_B1ms'
    tier: env == 'prod' ? 'GeneralPurpose' : 'Burstable'
  }
  properties: {
    version: '16'
    administratorLogin: adminUser
    administratorLoginPassword: adminPassword
    storage: { storageSizeGB: storageSizeGB }
    backup: {
      backupRetentionDays: env == 'prod' ? 14 : 7
      // Data residency: no cross-region copy of Accenture Confidential data.
      geoRedundantBackup: 'Disabled'
    }
    network: { publicNetworkAccess: 'Disabled' }
    createMode: 'Default'
  }
}

resource appDb 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  name: databaseName
  parent: pg
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: pg
  properties: {
    workspaceId: workspaceResourceId
    logs: [
      {
        category: 'PostgreSQLLogs'
        enabled: true
      }
    ]
  }
}

output serverId string = pg.id
output host string = pg.properties.fullyQualifiedDomainName
output databaseName string = appDb.name
