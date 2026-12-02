# Track 2: infrastructure as code.
# One command (`terraform apply`) creates the app environment; one (`terraform destroy`) removes it.
#
# The Speech, Language and AI Search services use free tiers that Azure allows only ONCE per
# subscription, so a second copy cannot be created. Terraform reads them as data sources
# and wires their endpoints and keys into the web app settings instead of copying them into code.

terraform {
  required_version = ">= 1.5"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
  }
}

provider "azurerm" {
  features {}
  subscription_id = var.subscription_id
}

# --- Shared AI services (already exist, read only) -------------------------------------------
data "azurerm_cognitive_account" "speech" {
  name                = var.speech_name
  resource_group_name = var.shared_resource_group
}

data "azurerm_cognitive_account" "language" {
  name                = var.language_name
  resource_group_name = var.shared_resource_group
}

data "azurerm_search_service" "search" {
  name                = var.search_name
  resource_group_name = var.shared_resource_group
}

# --- Created and removed by Terraform --------------------------------------------------------
resource "azurerm_resource_group" "rg" {
  name     = var.resource_group_name
  location = var.location
  tags     = { project = "cs345-podcast-indexer", managed_by = "terraform" }
}

resource "azurerm_log_analytics_workspace" "logs" {
  name                = "${var.prefix}-logs"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
}

resource "azurerm_application_insights" "insights" {
  name                = "${var.prefix}-insights"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  workspace_id        = azurerm_log_analytics_workspace.logs.id
  application_type    = "web"
}

resource "azurerm_service_plan" "plan" {
  name                = "${var.prefix}-plan"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  os_type             = "Linux"
  sku_name            = var.plan_sku
}

resource "azurerm_linux_web_app" "app" {
  name                = var.web_app_name
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  service_plan_id     = azurerm_service_plan.plan.id
  https_only          = true

  site_config {
    always_on        = false # not allowed on the free F1 tier
    app_command_line = "startup.sh"
    application_stack {
      python_version = "3.11"
    }
  }

  app_settings = {
    SCM_DO_BUILD_DURING_DEPLOYMENT        = "true"
    AZURE_SPEECH_KEY                      = data.azurerm_cognitive_account.speech.primary_access_key
    AZURE_SPEECH_REGION                   = var.speech_region
    AZURE_LANGUAGE_KEY                    = data.azurerm_cognitive_account.language.primary_access_key
    AZURE_LANGUAGE_ENDPOINT               = data.azurerm_cognitive_account.language.endpoint
    AZURE_SEARCH_ENDPOINT                 = "https://${var.search_name}.search.windows.net"
    AZURE_SEARCH_KEY                      = data.azurerm_search_service.search.primary_key
    APPLICATIONINSIGHTS_CONNECTION_STRING = azurerm_application_insights.insights.connection_string
  }
}
