output "service_url" {
  value       = google_cloud_run_v2_service.weather_concierge.uri
  description = "Deployed Cloud Run endpoint for Weather Concierge ADK."
}

output "runtime_service_account" {
  value       = google_service_account.agent_runtime.email
  description = "Least-privilege runtime service account email."
}

output "eval_bucket_url" {
  value       = google_storage_bucket.eval_artifacts.url
  description = "GCS bucket storing ADK golden evaluation sets."
}

output "api_key_secret_resource" {
  value       = google_secret_manager_secret.google_api_key.id
  description = "Secret Manager resource path for the Gemini API key."
}
