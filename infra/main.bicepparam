// Example parameters. Placeholders only: copy, fill in, and keep real values out of the repo.
using './main.bicep'

param location = 'westeurope'
param namePrefix = 'erpauto'
param imageTag = '<image-tag>'
param acrName = ''
param postgresAdminLogin = 'erpadmin'
// Read from the environment at deploy time, for example: export POSTGRES_ADMIN_PASSWORD='<strong-password>'
param postgresAdminPassword = readEnvironmentVariable('POSTGRES_ADMIN_PASSWORD')
param erpBaseUrl = 'https://<legacy-erp-host>'
param robotConcurrency = 3
param llmProvider = 'fake'
param foundryEndpoint = ''
param foundryDeployment = 'claude-sonnet-4-5'
param azureDiEndpoint = ''
param deployApps = true
