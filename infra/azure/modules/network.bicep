/*
  network.bicep — VNet, subnets and private DNS zones for the SPP Monitor data plane.

  Mirrors BigDealHunter's modules/network.bicep (aca-subnet delegated to
  Microsoft.App/environments + pe-subnet for private endpoints), with one more
  zone: Key Vault, because the financial data is Accenture Confidential and the
  vault that holds the connection strings is not allowed a public endpoint.

  Private DNS zone names are mandated by Azure; changing them breaks PE -> DNS.
*/

@description('Environment slug.')
@allowed(['dev', 'prod'])
param env string

param location string = resourceGroup().location

@description('Resource-name prefix.')
param prefix string = 'spp'

@description('VNet address space. Deliberately different from BigDealHunter (10.42.0.0/16) so the two can be peered later.')
param vnetAddressSpace string = '10.52.0.0/16'

@description('Container Apps subnet. A workload-profiles environment needs /27 or larger; /23 leaves room to grow (BDH precedent).')
param acaSubnetAddressPrefix string = '10.52.0.0/23'

@description('Private endpoint subnet.')
param peSubnetAddressPrefix string = '10.52.2.0/27'

var vnetName = '${prefix}-vnet-${env}'

resource vnet 'Microsoft.Network/virtualNetworks@2024-01-01' = {
  name: vnetName
  location: location
  properties: {
    addressSpace: { addressPrefixes: [vnetAddressSpace] }
    subnets: [
      {
        name: 'aca-subnet'
        properties: {
          addressPrefix: acaSubnetAddressPrefix
          delegations: [
            {
              name: 'aca-delegation'
              properties: { serviceName: 'Microsoft.App/environments' }
            }
          ]
        }
      }
      {
        name: 'pe-subnet'
        properties: {
          addressPrefix: peSubnetAddressPrefix
          privateEndpointNetworkPolicies: 'Disabled'
        }
      }
    ]
  }
}

var zones = [
  'privatelink.postgres.database.azure.com'
  'privatelink.blob.${environment().suffixes.storage}'
  'privatelink.openai.azure.com'
  'privatelink.vaultcore.azure.net'
]

resource dnsZones 'Microsoft.Network/privateDnsZones@2024-06-01' = [
  for z in zones: {
    name: z
    location: 'global'
  }
]

resource dnsLinks 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = [
  for (z, i) in zones: {
    parent: dnsZones[i]
    name: '${vnetName}-link'
    location: 'global'
    properties: {
      virtualNetwork: { id: vnet.id }
      registrationEnabled: false
    }
  }
]

output vnetId string = vnet.id
output vnetName string = vnet.name
output acaSubnetId string = vnet.properties.subnets[0].id
output peSubnetId string = vnet.properties.subnets[1].id
output postgresDnsZoneId string = dnsZones[0].id
output blobDnsZoneId string = dnsZones[1].id
output openaiDnsZoneId string = dnsZones[2].id
output keyVaultDnsZoneId string = dnsZones[3].id
