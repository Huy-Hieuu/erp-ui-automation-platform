# Azure deployment

This folder deploys the platform to Azure Container Apps with Bicep.
Everything lands in one resource group.

## What gets deployed

- Log Analytics workspace and a Container Apps managed environment (Consumption profile).
- A user-assigned managed identity used by all three apps.
- Azure Container Registry, created unless you pass `acrName` for an existing one in the same resource group, with AcrPull for the identity.
- Key Vault in RBAC mode, with Key Vault Secrets User for the identity.
- Azure Database for PostgreSQL Flexible Server 17 (Burstable B1ms) with the `erp_automation` database.
- Container app `api`: FastAPI, external ingress on port 8000.
- Container app `web`: nginx serving the review workspace and portal, external ingress on port 80, proxying `/api` to the api app through `API_UPSTREAM`.
- Container app `robots`: the browser worker, no ingress, 1 to 10 replicas.

The robots scale with a KEDA `postgresql` rule on `SELECT count(*) FROM jobs WHERE status='queued' AND run_after <= now()`, targeting 5 queued jobs per replica.
Apps read secrets as Key Vault references through the managed identity, so no secret value lives in the templates or in the repo.

## Secrets

| Key Vault secret | Env var | Used by | Source |
| --- | --- | --- | --- |
| `database-url` | `DATABASE_URL` | api, robots, KEDA rule | Written by the deployment from the server FQDN and `postgresAdminPassword` |
| `erp-username` | `ERP_USERNAME` | robots | Set by you |
| `erp-password` | `ERP_PASSWORD` | robots | Set by you |
| `anthropic-api-key` | `ANTHROPIC_API_KEY` | api | Set by you, only needed when `llmProvider=anthropic` |
| `foundry-api-key` | `AZURE_FOUNDRY_API_KEY` | api | Set by you, only needed when `llmProvider=foundry` |
| `azure-di-key` | `AZURE_DI_KEY` | api | Set by you, only needed when `azureDiEndpoint` is not empty |

The api also gets `LLM_PROVIDER`, `AZURE_DI_ENDPOINT`, and with `llmProvider=foundry` the plain values `AZURE_FOUNDRY_ENDPOINT` (`foundryEndpoint`) and `AZURE_FOUNDRY_DEPLOYMENT` (`foundryDeployment`, default `claude-sonnet-4-5`).
The robots only get `DATABASE_URL`, `ERP_BASE_URL`, the ERP credentials and `ROBOT_CONCURRENCY`.

## Robot sizing

Each robot replica runs headless Chromium with `ROBOT_CONCURRENCY` browser sessions.
Comfortable headroom for Chromium is about 2 CPU and 4Gi per replica.
The template uses 1 CPU and 2Gi with `robotConcurrency=3`, which is cheaper and fits the Consumption profile easily.
The tradeoff is that heavy ERP pages can make sessions slow or time out under that budget.
If you see that, either lower `robotConcurrency` and let KEDA add replicas, or raise the robots container to 2 CPU and 4Gi before raising concurrency.

## Network

PostgreSQL uses public access with the "Allow Azure services" firewall rule so the consumption environment and the KEDA scaler can reach it without a VNet.
That keeps the demo cheap and simple.
For production, put the environment in a VNet and switch the server to private access, which removes the public endpoint.

## Deploy manually

You need the Azure CLI, an existing resource group, and Owner (or Contributor plus User Access Administrator) on it, because the template creates role assignments.

1. Bootstrap the shared resources without the apps, since the secrets and images do not exist yet:

```bash
export POSTGRES_ADMIN_PASSWORD='<strong-password>'
az deployment group create \
  --resource-group <resource-group> \
  --template-file infra/main.bicep \
  --parameters imageTag=bootstrap erpBaseUrl='https://<legacy-erp-host>' \
    postgresAdminPassword="$POSTGRES_ADMIN_PASSWORD" deployApps=false \
  --query properties.outputs
```

2. Grant yourself Key Vault Secrets Officer on the vault from the `keyVaultName` output, then set the secrets you need:

```bash
az keyvault secret set --vault-name <key-vault-name> --name erp-username --value '<erp-user>'
az keyvault secret set --vault-name <key-vault-name> --name erp-password --value '<erp-password>'
```

3. Build and push the images to the registry from the `acrName` output:

```bash
az acr login --name <acr-name>
docker buildx build --target api -t <acr-name>.azurecr.io/erp-automation/api:<tag> --push .
docker buildx build --target robots -t <acr-name>.azurecr.io/erp-automation/robots:<tag> --push .
docker buildx build -t <acr-name>.azurecr.io/erp-automation/web:<tag> --push web
```

4. Deploy everything, reusing the registry name so the deployment keeps the same registry:

```bash
az deployment group create \
  --resource-group <resource-group> \
  --template-file infra/main.bicep \
  --parameters imageTag=<tag> acrName=<acr-name> erpBaseUrl='https://<legacy-erp-host>' \
    postgresAdminPassword="$POSTGRES_ADMIN_PASSWORD" \
  --query properties.outputs
```

The outputs `webUrl` and `apiUrl` are the public URLs.
`infra/main.bicepparam` is a placeholder example you can copy instead of passing parameters inline.

## Deploy from GitHub Actions

`.github/workflows/deploy.yml` runs on manual dispatch only and logs in to Azure with OIDC.
Run the bootstrap above once, then configure a GitHub environment with these variables: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_RESOURCE_GROUP`, `AZURE_ACR_NAME`, `ERP_BASE_URL`, and optionally `LLM_PROVIDER`, `AZURE_FOUNDRY_ENDPOINT`, `AZURE_FOUNDRY_DEPLOYMENT`, `AZURE_DI_ENDPOINT`, `ROBOT_CONCURRENCY`.
Add one environment secret, `POSTGRES_ADMIN_PASSWORD`.
The federated identity needs Contributor and User Access Administrator on the resource group, plus AcrPush on the registry.
