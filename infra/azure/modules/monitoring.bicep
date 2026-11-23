/*
  monitoring.bicep — Log Analytics workspace + workspace-based Application Insights.

  Same shape as BDH's log-analytics.bicep. No workspace key is emitted as an
  output: ARM records module outputs in deployment history, readable by anyone
  with deployments/read. Callers resolve the key with an `existing` reference
  plus listKeys() (see main.bicep), which is the pattern ARM redacts.
*/

param workspaceName string
param appInsightsName string
param location string = resourceGroup().location

@description('Retention in days. Logs must carry no financial figures (the app logs hashes, not values), but 30d is the floor for incident forensics.')
param retentionInDays int = 30

resource workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: workspaceName
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: retentionInDays
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: appInsightsName
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: workspace.id
  }
}

output workspaceId string = workspace.properties.customerId
output workspaceResourceId string = workspace.id
output appInsightsConnectionString string = appInsights.properties.ConnectionString
output appInsightsResourceId string = appInsights.id
