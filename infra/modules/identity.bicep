// User-assigned managed identity shared by the container apps.
// It pulls images from the registry and reads secrets from Key Vault.

@description('Azure region for the resources.')
param location string

@description('Prefix used to name the resources.')
param namePrefix string

@description('Tags applied to every resource.')
param tags object

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2024-11-30' = {
  name: '${namePrefix}-apps-id'
  location: location
  tags: tags
}

output id string = identity.id
output principalId string = identity.properties.principalId
