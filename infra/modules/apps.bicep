// Container Apps: api (external ingress 8000), web (external ingress 80) and the robots worker (no ingress, KEDA scaled).
// Secrets are Key Vault references resolved by the shared user-assigned identity; no values live in this template.

@description('Azure region for the resources.')
param location string

@description('Prefix used to name the resources.')
param namePrefix string

@description('Container Apps managed environment resource id.')
param environmentId string

@description('User-assigned managed identity resource id (AcrPull + Key Vault Secrets User).')
param identityId string

@description('Registry login server, for example myacr.azurecr.io.')
param registryServer string

@description('Image tag to deploy for all three images.')
param imageTag string

@description('Key Vault URI ending with a slash.')
param keyVaultUri string

@description('Base URL of the legacy ERP the robots drive.')
param erpBaseUrl string

@description('Concurrent browser sessions per robot replica.')
param robotConcurrency int

@description('LLM provider for decision support.')
param llmProvider string

@description('Azure AI Foundry endpoint, used when llmProvider is foundry.')
param foundryEndpoint string

@description('Azure AI Foundry model deployment name, used when llmProvider is foundry.')
param foundryDeployment string

@description('Azure Document Intelligence endpoint. Empty keeps the local Tesseract reader.')
param azureDiEndpoint string

@description('Tags applied to every resource.')
param tags object

var useAnthropic = llmProvider == 'anthropic'
var useFoundry = llmProvider == 'foundry'
var useAzureDi = !empty(azureDiEndpoint)

func kvSecret(vaultUri string, secretName string, identity string) object => {
  name: secretName
  keyVaultUrl: '${vaultUri}secrets/${secretName}'
  identity: identity
}

var registries = [
  {
    server: registryServer
    identity: identityId
  }
]

var databaseSecrets = [
  kvSecret(keyVaultUri, 'database-url', identityId)
]
var erpSecrets = [
  kvSecret(keyVaultUri, 'erp-username', identityId)
  kvSecret(keyVaultUri, 'erp-password', identityId)
]
var anthropicSecrets = useAnthropic ? [kvSecret(keyVaultUri, 'anthropic-api-key', identityId)] : []
var foundrySecrets = useFoundry ? [kvSecret(keyVaultUri, 'foundry-api-key', identityId)] : []
var azureDiSecrets = useAzureDi ? [kvSecret(keyVaultUri, 'azure-di-key', identityId)] : []

var apiEnv = concat(
  [
    { name: 'DATABASE_URL', secretRef: 'database-url' }
    { name: 'LLM_PROVIDER', value: llmProvider }
  ],
  useAnthropic ? [{ name: 'ANTHROPIC_API_KEY', secretRef: 'anthropic-api-key' }] : [],
  useFoundry
    ? [
        { name: 'AZURE_FOUNDRY_ENDPOINT', value: foundryEndpoint }
        { name: 'AZURE_FOUNDRY_DEPLOYMENT', value: foundryDeployment }
        { name: 'AZURE_FOUNDRY_API_KEY', secretRef: 'foundry-api-key' }
      ]
    : [],
  useAzureDi
    ? [
        { name: 'AZURE_DI_ENDPOINT', value: azureDiEndpoint }
        { name: 'AZURE_DI_KEY', secretRef: 'azure-di-key' }
      ]
    : []
)

var robotEnv = [
  { name: 'DATABASE_URL', secretRef: 'database-url' }
  { name: 'ERP_BASE_URL', value: erpBaseUrl }
  { name: 'ERP_USERNAME', secretRef: 'erp-username' }
  { name: 'ERP_PASSWORD', secretRef: 'erp-password' }
  { name: 'ROBOT_CONCURRENCY', value: string(robotConcurrency) }
]

var userIdentity = {
  type: 'UserAssigned'
  userAssignedIdentities: {
    '${identityId}': {}
  }
}

resource api 'Microsoft.App/containerApps@2025-01-01' = {
  name: '${namePrefix}-api'
  location: location
  tags: tags
  identity: userIdentity
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      registries: registries
      secrets: concat(databaseSecrets, anthropicSecrets, foundrySecrets, azureDiSecrets)
    }
    template: {
      containers: [
        {
          name: 'api'
          image: '${registryServer}/erp-automation/api:${imageTag}'
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: apiEnv
          probes: [
            {
              type: 'Readiness'
              httpGet: {
                path: '/api/health'
                port: 8000
              }
              periodSeconds: 10
            }
            {
              type: 'Liveness'
              httpGet: {
                path: '/api/health'
                port: 8000
              }
              initialDelaySeconds: 10
              periodSeconds: 30
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 3
      }
    }
  }
}

resource web 'Microsoft.App/containerApps@2025-01-01' = {
  name: '${namePrefix}-web'
  location: location
  tags: tags
  identity: userIdentity
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 80
        transport: 'auto'
        allowInsecure: false
      }
      registries: registries
    }
    template: {
      containers: [
        {
          name: 'web'
          image: '${registryServer}/erp-automation/web:${imageTag}'
          resources: {
            cpu: json('0.25')
            memory: '0.5Gi'
          }
          env: [
            // nginx proxies /api to the api app over the environment's ingress (TLS with SNI).
            { name: 'API_UPSTREAM', value: 'https://${api.properties.configuration.ingress.fqdn}' }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 3
      }
    }
  }
}

// Each replica runs headless Chromium with ROBOT_CONCURRENCY browser contexts.
// 1 CPU / 2Gi keeps the default of 3 sessions stable; raise to 2 CPU / 4Gi before raising concurrency.
resource robots 'Microsoft.App/containerApps@2025-01-01' = {
  name: '${namePrefix}-robots'
  location: location
  tags: tags
  identity: userIdentity
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      registries: registries
      secrets: concat(databaseSecrets, erpSecrets)
    }
    template: {
      containers: [
        {
          name: 'robots'
          image: '${registryServer}/erp-automation/robots:${imageTag}'
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
          env: robotEnv
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 10
        rules: [
          {
            name: 'queued-jobs'
            custom: {
              type: 'postgresql'
              metadata: {
                query: 'SELECT count(*) FROM jobs WHERE status=\'queued\' AND run_after <= now()'
                targetQueryValue: '5'
              }
              auth: [
                {
                  secretRef: 'database-url'
                  triggerParameter: 'connection'
                }
              ]
            }
          }
        ]
      }
    }
  }
}

output apiUrl string = 'https://${api.properties.configuration.ingress.fqdn}'
output webUrl string = 'https://${web.properties.configuration.ingress.fqdn}'
