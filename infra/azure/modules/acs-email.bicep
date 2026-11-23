/*
  acs-email.bicep — Azure Communication Services Email for the alert emails (ADR-0029). DESIGN v0, NEVER deployed.

  Resources: Email Communication Service -> Email Domain -> sender username; Communication Service linked to the
  domain; an optional role assignment so the app's user-assigned managed identity can send (Entra auth, no keys).

  Two domain modes:
    azure-managed   <guid>.azurecomm.net, DoNotReply-style sender, low sending limits. DEV ONLY.
    custom-verified an Accenture-owned domain. The ownership (TXT), SPF (TXT) and DKIM (2 x CNAME) records are
                    published by Accenture IT in the domain's DNS zone: this template only OUTPUTS the records to
                    ask for (verificationRecords). Sending from an Accenture domain needs Accenture IT approval.

  What this does not (cannot) do, see docs/design/09-AZURE-ARCHITECTURE.md §14:
    - ACS Email has no private endpoint for sending: the message (subject + body) leaves the VNet towards the ACS
      service (data location Europe). That is why the default mode is "solo enlace" (no figures) until the SPP data
      owner approves figures by email.
    - Local auth (access keys) cannot be switched off on the resource at the time of writing; the app never reads a
      key (no connection string in Key Vault) and uses DefaultAzureCredential. Restrict "Contributor" accordingly.
*/

@description('Resource-name prefix.')
param prefix string = 'spp'

@allowed(['dev', 'prod'])
param env string

@description('Data location of the ACS resources (a geography, not a region). Europe keeps data in the EU.')
@allowed(['Europe'])
param dataLocation string = 'Europe'

@allowed(['azure-managed', 'custom-verified'])
param domainMode string = 'azure-managed'

@description('FQDN of the Accenture-owned sending domain (custom-verified only), e.g. alerts.<accenture-domain>.')
param customDomainName string = ''

@description('Local part of the sender address.')
param senderUsername string = 'spp-monitor'

@description('Principal id of the app managed identity allowed to send. Empty = no role assignment (assign by hand).')
param senderPrincipalId string = ''

param costCenter string = 'spp-monitor'

var tags = { app: 'spp-monitor', env: env, costCenter: costCenter, purpose: 'alert-emails' }
var managed = domainMode == 'azure-managed'

resource emailService 'Microsoft.Communication/emailServices@2023-04-01' = {
  name: '${prefix}-email-${env}'
  location: 'global'
  tags: tags
  properties: { dataLocation: dataLocation }
}

resource domain 'Microsoft.Communication/emailServices/domains@2023-04-01' = {
  parent: emailService
  name: managed ? 'AzureManagedDomain' : customDomainName
  location: 'global'
  tags: tags
  properties: {
    domainManagement: managed ? 'AzureManaged' : 'CustomerManaged'
    userEngagementTracking: 'Disabled' // no open/click tracking pixels: privacy, and the mail holds no marketing
  }
}

resource sender 'Microsoft.Communication/emailServices/domains/senderUsernames@2023-04-01' = {
  parent: domain
  name: senderUsername
  properties: { username: senderUsername, displayName: 'SPP Monitor' }
}

resource comm 'Microsoft.Communication/communicationServices@2023-04-01' = {
  name: '${prefix}-comm-${env}'
  location: 'global'
  tags: tags
  properties: {
    dataLocation: dataLocation
    linkedDomains: [domain.id]
  }
}

// "Communication and Email Service Owner" on the Communication Service only (verify the role id in preflight).
resource rSend 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(senderPrincipalId)) {
  name: guid(comm.id, senderPrincipalId, 'CommunicationAndEmailServiceOwner')
  scope: comm
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '09976791-48a7-449e-bb21-39d1a415f350')
    principalId: senderPrincipalId
    principalType: 'ServicePrincipal'
  }
}

output endpoint string = 'https://${comm.properties.hostName}'
output senderAddress string = '${senderUsername}@${domain.properties.fromSenderDomain}'
@description('Custom domain only: the TXT / SPF / DKIM records Accenture IT must publish (empty for azure-managed).')
output verificationRecords object = domain.properties.verificationRecords
