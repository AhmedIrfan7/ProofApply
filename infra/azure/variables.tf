variable "subscription_id" {
  type        = string
  description = "Your Azure subscription. \"az account show --query id\" prints it."
}

variable "location" {
  type        = string
  default     = "germanywestcentral"
  description = "Close to the database, because every page asks it several times."
}

variable "image" {
  type        = string
  description = "The container with its exact version, such as ghcr.io/you/proofapply:1a2b3c4."

  validation {
    condition     = can(regex("(:[^:/]+|@sha256:[0-9a-f]{64})$", var.image)) && !endswith(var.image, ":latest")
    error_message = "Name an exact version, so that you always know what runs."
  }
}

variable "models" {
  type = object({
    model       = string
    url         = string
    price       = list(number)
    judge_model = string
    judge_url   = string
    judge_price = list(number)
  })
  description = "The model that writes, and one from another company that checks. Prices are dollars for a million tokens in and out, and they decide when the free money is used up."
}

variable "alert_email" {
  type        = string
  description = "Gets a message when Azure costs come close to the budget."
}

variable "budget" {
  type        = number
  default     = 10
  description = "Dollars a month. Azure only warns you. It does not switch anything off."
}

variable "budget_start" {
  type        = string
  description = "The first day of this month, such as 2027-03-01."
}

# Secrets. Keep them in a file that ends in .tfvars, which Git ignores here. Terraform also
# writes them to its state file, so keep that file private too.

variable "secret" {
  type        = string
  sensitive   = true
  description = "PROOFAPPLY_SECRET. At least 32 random characters that never change."

  validation {
    condition     = length(var.secret) >= 32
    error_message = "Use at least 32 characters."
  }
}

variable "database" {
  type        = string
  sensitive   = true
  description = "The address for the user proofapply_app. Never use the owner's address here."

  validation {
    condition     = can(regex("^postgres(ql)?://proofapply_app:.*sslmode=(require|verify-full)", var.database))
    error_message = "Use the user proofapply_app and add sslmode=verify-full."
  }
}

variable "github_client_id" {
  type = string
}

variable "github_client_secret" {
  type      = string
  sensitive = true
}

variable "api_key" {
  type      = string
  sensitive = true
}

variable "judge_api_key" {
  type      = string
  sensitive = true
}

variable "tavily_api_key" {
  type        = string
  sensitive   = true
  description = "For company research. An empty text turns it off."
  default     = ""
}
