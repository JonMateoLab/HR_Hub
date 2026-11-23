/*
  private-endpoint.bicep — one private endpoint + its DNS zone group.

  BDH wrote one monolithic private-endpoints.bicep; here the same pattern is a
  single reusable module called once per service (postgres, blob, openai, vault),
  so adding a service is one call in main.bicep and not an edit to a shared file.
*/

param name string
param location string = resourceGroup().location
param subnetId string

@description('Resource ID of the service the endpoint connects to.')
param targetResourceId string

@description('Private Link group: postgresqlServer | blob | account | vault.')
param groupId string

@description('Resource ID of the matching privatelink.* private DNS zone.')
param dnsZoneId string

resource pe 'Microsoft.Network/privateEndpoints@2024-01-01' = {
  name: 'pe-${name}'
  location: location
  properties: {
    subnet: { id: subnetId }
    privateLinkServiceConnections: [
      {
        name: '${name}-link'
        properties: {
          privateLinkServiceId: targetResourceId
          groupIds: [groupId]
        }
      }
    ]
  }
}

resource dns 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-01-01' = {
  parent: pe
  name: 'default'
  properties: {
    privateDnsZoneConfigs: [
      {
        name: 'config'
        properties: { privateDnsZoneId: dnsZoneId }
      }
    ]
  }
}

output id string = pe.id
