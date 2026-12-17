// Azure Container Registry for the platform images.
// Creates the registry unless an existing one (same resource group) is reused, then grants AcrPull to the apps identity.

@description('Azure region for the resources.')
param location string

@description('Registry name (alphanumeric, globally unique).')
param name string

@description('Create the registry. Set to false to reuse an existing registry with this name in the resource group.')
param create bool

@description('Principal id of the managed identity that pulls images.')
param pullPrincipalId string

@description('Tags applied to every resource.')
param tags object

// Built-in role: AcrPull.
var acrPullRoleId = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d')

resource newRegistry 'Microsoft.ContainerRegistry/registries@2025-11-01' = if (create) {
  name: name
  location: location
  tags: tags
  sku: {
    name: 'Basic'
  }
  properties: {
    adminUserEnabled: false
  }
}

resource registry 'Microsoft.ContainerRegistry/registries@2025-11-01' existing = {
  name: name
}

resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, pullPrincipalId, acrPullRoleId)
  scope: registry
  properties: {
    roleDefinitionId: acrPullRoleId
    principalId: pullPrincipalId
    principalType: 'ServicePrincipal'
  }
  dependsOn: [
    newRegistry
  ]
}

output name string = registry.name
output loginServer string = '${registry.name}.azurecr.io'
