output "address" {
  value       = "https://${local.host}"
  description = "The website."
}

output "github_callback" {
  value       = "https://${local.host}/api/signed-in"
  description = "Enter this in your GitHub OAuth App as the callback URL."
}
