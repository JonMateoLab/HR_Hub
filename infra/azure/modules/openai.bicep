/*
  openai.bicep — dedicated Azure OpenAI account for SPP Monitor (Consulta).

  Same reasoning as BDH: its own account gives its own cost line, quota and (here)
  its own network boundary. Differences:
    - disableLocalAuth true: no API key exists. The Container Apps identity gets
      "Cognitive Services OpenAI User" and the client uses an Entra token
      (azure-identity get_bearer_token_provider). BDH kept key auth and noted the
      managed-identity rewrite as "worth doing deliberately" — SPP's llm client is
      written fresh (T4), so it is done from the start.
    - publicNetworkAccess Disabled + private endpoint (BDH end state).
    - DataZoneStandard: inference stays inside the EU data zone. Consulta only
      ever sends aggregates (ADR-0004); the zone is defence in depth, not the
      confidentiality control.

  The model name is a parameter and NOT assumed available: preflight.sh checks
  that it is offered in the region on this SKU before any deploy.
*/

param accountName string
param location string = resourceGroup().location

@allowed(['dev', 'prod'])
param env string

param costCenter string = 'spp-monitor'

@description('Deployment name the app addresses. Must equal AZURE_OPENAI_DEPLOYMENT in container-apps.bicep (single source: main.bicep).')
param chatDeploymentName string

@description('Model name. Answers are read by partners, so the upper tier BDH uses for plan generation is the default; verify with preflight.')
param chatModelName string

@description('Model version. Empty lets Azure select the default version.')
param chatModelVersion string = ''

@description('Capacity in thousands of tokens per minute. Consulta is a handful of users; 20 is ample.')
param chatCapacity int = 20

@allowed(['DataZoneStandard', 'GlobalStandard', 'Standard'])
param skuName string = 'DataZoneStandard'

resource account 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: accountName
  location: location
  kind: 'OpenAI'
  sku: { name: 'S0' }
  tags: {
    product: costCenter
    'cost-center': costCenter
    env: env
  }
  properties: {
    customSubDomainName: accountName
    disableLocalAuth: true
    publicNetworkAccess: 'Disabled'
    networkAcls: {
      defaultAction: 'Deny'
      ipRules: []
      virtualNetworkRules: []
    }
  }
}

resource chat 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: account
  name: chatDeploymentName
  sku: {
    name: skuName
    capacity: chatCapacity
  }
  properties: {
    model: union(
      {
        format: 'OpenAI'
        name: chatModelName
      },
      empty(chatModelVersion) ? {} : { version: chatModelVersion }
    )
  }
}

output accountId string = account.id
output accountName string = account.name
output endpoint string = account.properties.endpoint
output chatDeploymentName string = chat.name
