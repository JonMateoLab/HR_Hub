/*
  acr.bicep — container registry. Pulled with managed identity (AcrPull); the
  admin user stays off. Images contain code only, never data, so a public
  endpoint is accepted (same call as BDH). Basic dev, Standard prod: Premium (private
  link, geo-replication, zone redundancy) is not needed while the registry holds code only.
*/

param acrName string
param location string = resourceGroup().location

@allowed(['dev', 'prod'])
param env string

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: acrName
  location: location
  sku: { name: env == 'prod' ? 'Standard' : 'Basic' }
  properties: {
    adminUserEnabled: false
    publicNetworkAccess: 'Enabled'
  }
}

output acrId string = acr.id
output acrName string = acr.name
output loginServer string = acr.properties.loginServer
