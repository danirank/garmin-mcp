using './main.bicep'

// Defaults suit a personal deployment. Override on the command line, e.g.
//   --parameters keyVaultAdminPrincipalId=$(az ad signed-in-user show --query id -o tsv)

param baseName = 'garminmcp'
param pythonVersion = '3.13'
param instanceMemoryMB = 2048
param maximumInstanceCount = 10
param garminApiBaseUrl = 'https://personal.connectapi.garmin.com'
param keyVaultPurgeProtection = false
param logRetentionInDays = 30
