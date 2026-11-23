/*
  aca-env.bicep — VNet-integrated Container Apps environment (workload profiles).

  BDH ended up on exactly this shape (bdh-aca-env-dev-vnet) after first creating a
  non-VNet environment and having to rebuild it. SPP starts there. Workload
  profiles (Consumption) are used because BDH found them more reliably
  provisionable in West Europe than the legacy Consumption-only SKU.

  The environment's generated defaultDomain contains a random component, so
  anything needing the public URL (Entra redirect URI) must read it AFTER this
  deploys — see the `frontendUrl` output in main.bicep.
*/

param envName string
param location string = resourceGroup().location
param logAnalyticsWorkspaceId string

@secure()
param logAnalyticsWorkspaceKey string

param infrastructureSubnetId string

@description('false = public ingress on a static IP (frontend reachable from the Accenture network, gated by Entra + IP allowlist); true = reachable only from inside the VNet (needs VPN/ExpressRoute). Open decision, see doc §10.')
param internalLoadBalancer bool = false

@description('Zone redundancy for prod. Requires a zone-redundant-capable region and subnet (West Europe is).')
param zoneRedundant bool = false

resource acaEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: envName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalyticsWorkspaceId
        sharedKey: logAnalyticsWorkspaceKey
      }
    }
    vnetConfiguration: {
      infrastructureSubnetId: infrastructureSubnetId
      internal: internalLoadBalancer
    }
    workloadProfiles: [
      {
        name: 'Consumption'
        workloadProfileType: 'Consumption'
      }
    ]
    zoneRedundant: zoneRedundant
  }
}

output envId string = acaEnv.id
output envName string = acaEnv.name
output defaultDomain string = acaEnv.properties.defaultDomain
