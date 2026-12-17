// Key Vault in RBAC mode holding the runtime secrets.
// The apps identity gets Key Vault Secrets User so Container Apps can resolve secret references.
// Only `database-url` is written here, composed from the server FQDN and the secure admin password parameter.
// erp-username, erp-password, anthropic-api-key and azure-di-key are set out of band (see infra/README.md).

@description('Azure region for the resources.')
param location string

@description('Key Vault name (3-24 chars, globally unique).')
param name string

@description('Principal id of the managed identity that reads secrets.')
param readerPrincipalId string

@description('Connection string stored as the database-url secret.')
@secure()
param databaseUrl string

@description('Tags applied to every resource.')
param tags object

// Built-in role: Key Vault Secrets User.
var secretsUserRoleId = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6')

resource vault 'Microsoft.KeyVault/vaults@2026-05-15' = {
  name: name
  location: location
  tags: tags
  properties: {
    tenantId: subscription().tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    publicNetworkAccess: 'Enabled'
  }
}

resource secretsUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(vault.id, readerPrincipalId, secretsUserRoleId)
  scope: vault
  properties: {
    roleDefinitionId: secretsUserRoleId
    principalId: readerPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource databaseUrlSecret 'Microsoft.KeyVault/vaults/secrets@2026-05-15' = {
  parent: vault
  name: 'database-url'
  properties: {
    value: databaseUrl
    contentType: 'text/plain'
  }
}

output name string = vault.name
output uri string = vault.properties.vaultUri
