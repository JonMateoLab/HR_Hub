/*
  kv-secret.bicep — writes one secret through ARM (control plane).

  The value arrives as a @secure() parameter and is never emitted as an output.
  Written through ARM so it works while the vault has public access disabled.
*/

param kvName string
param secretName string

@secure()
param secretValue string

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: kvName
}

resource secret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: secretName
  properties: {
    value: secretValue
    attributes: { enabled: true }
  }
}

output secretUri string = secret.properties.secretUri
output secretUriWithVersion string = secret.properties.secretUriWithVersion
