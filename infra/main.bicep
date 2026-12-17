// ERP UI automation platform on Azure Container Apps.
// Deploys: Log Analytics + Container Apps environment, managed identity, container registry, Key Vault,
// PostgreSQL Flexible Server and the api, web and robots container apps.

targetScope = 'resourceGroup'

@description('Azure region for all resources.')
param location string = resourceGroup().location

@description('Short lowercase prefix for resource names.')
@minLength(3)
@maxLength(10)
param namePrefix string = 'erpauto'

@description('Image tag for the api, robots and web images.')
param imageTag string

@description('Name of an existing container registry in this resource group. Empty creates a new one.')
param acrName string = ''

@description('PostgreSQL administrator login.')
param postgresAdminLogin string = 'erpadmin'

@description('PostgreSQL administrator password. Pass at deploy time, never commit it.')
@secure()
param postgresAdminPassword string

@description('Base URL of the legacy ERP the robots drive through its screens.')
param erpBaseUrl string

@description('Concurrent browser sessions per robot replica.')
@minValue(1)
@maxValue(8)
param robotConcurrency int = 3

@description('LLM provider for decision support.')
@allowed([
  'fake'
  'anthropic'
  'foundry'
])
param llmProvider string = 'fake'

@description('Azure AI Foundry endpoint, used when llmProvider is foundry (for example https://<resource>.services.ai.azure.com/anthropic).')
param foundryEndpoint string = ''

@description('Azure AI Foundry model deployment name, used when llmProvider is foundry.')
param foundryDeployment string = 'claude-sonnet-4-5'

@description('Azure Document Intelligence endpoint. Empty keeps the local Tesseract reader.')
param azureDiEndpoint string = ''

@description('Deploy the container apps. Set to false on the first run, before Key Vault secrets and images exist.')
param deployApps bool = true

var suffix = uniqueString(resourceGroup().id)
var tags = {
  project: 'erp-ui-automation-platform'
}
var databaseName = 'erp_automation'
var registryName = empty(acrName) ? take(replace('${namePrefix}acr${suffix}', '-', ''), 50) : acrName

module environment 'modules/environment.bicep' = {
  name: 'environment'
  params: {
    location: location
    namePrefix: namePrefix
    tags: tags
  }
}

module identity 'modules/identity.bicep' = {
  name: 'identity'
  params: {
    location: location
    namePrefix: namePrefix
    tags: tags
  }
}

module registry 'modules/registry.bicep' = {
  name: 'registry'
  params: {
    location: location
    name: registryName
    create: empty(acrName)
    pullPrincipalId: identity.outputs.principalId
    tags: tags
  }
}

module postgres 'modules/postgres.bicep' = {
  name: 'postgres'
  params: {
    location: location
    name: '${namePrefix}-pg-${suffix}'
    adminLogin: postgresAdminLogin
    adminPassword: postgresAdminPassword
    databaseName: databaseName
    tags: tags
  }
}

module keyVault 'modules/keyvault.bicep' = {
  name: 'keyvault'
  params: {
    location: location
    name: take('${namePrefix}-kv-${suffix}', 24)
    readerPrincipalId: identity.outputs.principalId
    databaseUrl: 'postgresql://${uriComponent(postgresAdminLogin)}:${uriComponent(postgresAdminPassword)}@${postgres.outputs.fqdn}:5432/${databaseName}?sslmode=require'
    tags: tags
  }
}

module apps 'modules/apps.bicep' = if (deployApps) {
  name: 'apps'
  params: {
    location: location
    namePrefix: namePrefix
    environmentId: environment.outputs.environmentId
    identityId: identity.outputs.id
    registryServer: registry.outputs.loginServer
    imageTag: imageTag
    keyVaultUri: keyVault.outputs.uri
    erpBaseUrl: erpBaseUrl
    robotConcurrency: robotConcurrency
    llmProvider: llmProvider
    foundryEndpoint: foundryEndpoint
    foundryDeployment: foundryDeployment
    azureDiEndpoint: azureDiEndpoint
    tags: tags
  }
}

output acrName string = registry.outputs.name
output keyVaultName string = keyVault.outputs.name
output webUrl string = deployApps ? apps!.outputs.webUrl : ''
output apiUrl string = deployApps ? apps!.outputs.apiUrl : ''
