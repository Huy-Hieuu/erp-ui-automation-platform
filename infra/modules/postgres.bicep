// Azure Database for PostgreSQL Flexible Server (v17, Burstable B1ms) with the erp_automation database.
//
// Network note: this demo uses public access with the "Allow Azure services" firewall rule so the
// Container Apps consumption environment (and its KEDA scaler) can connect without a VNet.
// For production, deploy the environment into a VNet and switch the server to private access
// (delegated subnet + private DNS zone), which removes the public endpoint entirely.

@description('Azure region for the resources.')
param location string

@description('Server name (globally unique, lowercase).')
param name string

@description('Administrator login name.')
param adminLogin string

@description('Administrator password.')
@secure()
param adminPassword string

@description('Application database name.')
param databaseName string

@description('Tags applied to every resource.')
param tags object

resource server 'Microsoft.DBforPostgreSQL/flexibleServers@2025-08-01' = {
  name: name
  location: location
  tags: tags
  sku: {
    name: 'Standard_B1ms'
    tier: 'Burstable'
  }
  properties: {
    version: '17'
    administratorLogin: adminLogin
    administratorLoginPassword: adminPassword
    authConfig: {
      activeDirectoryAuth: 'Disabled'
      passwordAuth: 'Enabled'
    }
    storage: {
      storageSizeGB: 32
      autoGrow: 'Enabled'
    }
    backup: {
      backupRetentionDays: 7
      geoRedundantBackup: 'Disabled'
    }
    highAvailability: {
      mode: 'Disabled'
    }
    network: {
      publicNetworkAccess: 'Enabled'
    }
  }
}

// 0.0.0.0 - 0.0.0.0 is the special rule meaning "allow connections from Azure services".
resource allowAzureServices 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2025-08-01' = {
  parent: server
  name: 'AllowAllAzureServicesAndResourcesWithinAzureIps'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

resource database 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2025-08-01' = {
  parent: server
  name: databaseName
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

output fqdn string = server.properties.fullyQualifiedDomainName
output databaseName string = database.name
