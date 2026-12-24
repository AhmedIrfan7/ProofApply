# Runs without an Azure account: terraform test
mock_provider "azurerm" {
  mock_resource "azurerm_container_app_environment" {
    defaults = {
      id             = "/subscriptions/0/resourceGroups/x/providers/Microsoft.App/managedEnvironments/x"
      default_domain = "example.azurecontainerapps.io"
    }
  }
  mock_resource "azurerm_resource_group" {
    defaults = { id = "/subscriptions/0/resourceGroups/x" }
  }
}

variables {
  subscription_id = "00000000-0000-0000-0000-000000000000"
  image           = "ghcr.io/someone/proofapply:1a2b3c4"
  models = {
    model       = "writer", url = "https://one.example/v1", price = [0.1, 0.5]
    judge_model = "judge", judge_url = "https://two.example/v1", judge_price = [1, 6]
  }
  alert_email          = "someone@example.com"
  budget_start         = "2027-03-01"
  secret               = "only for a test, not a real secret"
  database             = "postgresql://proofapply_app:x@db.example/x?sslmode=verify-full"
  github_client_id     = "x"
  github_client_secret = "x"
  api_key              = "x"
  judge_api_key        = "x"
}

run "website" {
  assert {
    condition     = output.github_callback == "https://proofapply.example.azurecontainerapps.io/api/signed-in"
    error_message = "GitHub would send students to the wrong address"
  }
  assert {
    condition     = azurerm_container_app.this.template[0].max_replicas == 1
    error_message = "Two copies would not know about each other's work"
  }
  assert {
    condition     = length(azurerm_container_app.this.secret) == 5
    error_message = "Every secret that is set must reach the app, and an empty one must not"
  }
}

run "owner_of_the_database_is_refused" {
  command = plan
  variables {
    database = "postgresql://owner:x@db.example/x?sslmode=verify-full"
  }
  expect_failures = [var.database]
}

run "unclear_version_is_refused" {
  command = plan
  variables {
    image = "ghcr.io/someone/proofapply:latest"
  }
  expect_failures = [var.image]
}
