locals {
  name = "proofapply"
  # Azure chooses the end of the address, and we need to know it before the app starts.
  host = "${local.name}.${azurerm_container_app_environment.this.default_domain}"

  secrets = {
    for name, value in {
      PROOFAPPLY_SECRET        = var.secret
      PROOFAPPLY_DATABASE      = var.database
      GITHUB_CLIENT_SECRET     = var.github_client_secret
      PROOFAPPLY_API_KEY       = var.api_key
      PROOFAPPLY_JUDGE_API_KEY = var.judge_api_key
      TAVILY_API_KEY           = var.tavily_api_key
    } : name => value if nonsensitive(value != "")
  }
}

resource "azurerm_resource_group" "this" {
  name     = local.name
  location = var.location
}

resource "azurerm_container_app_environment" "this" {
  name                = local.name
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
}

resource "azurerm_container_app" "this" {
  name                         = local.name
  resource_group_name          = azurerm_resource_group.this.name
  container_app_environment_id = azurerm_container_app_environment.this.id
  revision_mode                = "Single"

  ingress {
    external_enabled = true
    target_port      = 8000

    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  dynamic "secret" {
    for_each = nonsensitive(toset(keys(local.secrets)))
    content {
      name  = lower(replace(secret.value, "_", "-"))
      value = local.secrets[secret.value]
    }
  }

  template {
    # With no visitors nothing runs, and nothing costs money. The queue is in the memory of
    # the program, so there can never be two of them.
    min_replicas = 0
    max_replicas = 1
    # Longer than one application takes, for students who close the page while it works.
    cooldown_period_in_seconds       = 900
    termination_grace_period_seconds = 60

    container {
      name  = local.name
      image = var.image
      # Six normal projects are read in 22 seconds with this. It stays free for about 100
      # hours a month.
      cpu    = 0.5
      memory = "1Gi"
      args = concat(
        ["host", "--host", "0.0.0.0", "--site", "/srv/site"],
        ["--workers", "2", "--memory-mb", "600"],
        ["--model", var.models.model, "--url", var.models.url, "--price"],
        [for price in var.models.price : tostring(price)],
        ["--judge-model", var.models.judge_model, "--judge-url", var.models.judge_url],
        ["--judge-price"],
        [for price in var.models.judge_price : tostring(price)],
      )

      env {
        name  = "PROOFAPPLY_ORIGIN"
        value = "https://${local.host}"
      }

      env {
        name  = "GITHUB_CLIENT_ID"
        value = var.github_client_id
      }

      dynamic "env" {
        for_each = nonsensitive(toset(keys(local.secrets)))
        content {
          name        = env.value
          secret_name = lower(replace(env.value, "_", "-"))
        }
      }

      startup_probe {
        transport               = "HTTP"
        path                    = "/healthz"
        port                    = 8000
        interval_seconds        = 3
        failure_count_threshold = 20
      }

      liveness_probe {
        transport        = "HTTP"
        path             = "/healthz"
        port             = 8000
        interval_seconds = 30
      }
    }
  }
}

resource "azurerm_consumption_budget_resource_group" "this" {
  name              = local.name
  resource_group_id = azurerm_resource_group.this.id
  amount            = var.budget
  time_grain        = "Monthly"

  time_period {
    start_date = "${var.budget_start}T00:00:00Z"
  }

  dynamic "notification" {
    for_each = [50, 90]
    content {
      operator       = "GreaterThan"
      threshold      = notification.value
      contact_emails = [var.alert_email]
    }
  }
}
