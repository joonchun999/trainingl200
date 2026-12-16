variable "project_id" {
  type        = string
  description = "Google Cloud project ID for Weather Concierge deployment."
}

variable "region" {
  type        = string
  default     = "us-central1"
  description = "Google Cloud region for Cloud Run, Secret Manager, and Artifact Registry."
}

variable "service_name" {
  type        = string
  default     = "weather-concierge-adk"
  description = "Cloud Run service name."
}

variable "service_account_id" {
  type        = string
  default     = "weather-concierge-sa"
  description = "Service account ID for least-privilege agent execution."
}

variable "artifact_repo_id" {
  type        = string
  default     = "weather-concierge"
  description = "Artifact Registry repository ID."
}

variable "api_key_secret_id" {
  type        = string
  default     = "weather-concierge-google-api-key"
  description = "Secret Manager secret ID storing the Gemini API key."
}

variable "webhook_secret_id" {
  type        = string
  default     = "weather-concierge-webhook-secret"
  description = "Secret Manager secret ID storing the optional advisory webhook secret."
}

variable "container_image" {
  type        = string
  default     = "us-docker.pkg.dev/cloudrun/container/hello"
  description = "Container image URI built for Weather Concierge ADK."
}

variable "fast_model" {
  type        = string
  default     = "gemini-2.5-flash"
  description = "Fast-tier Gemini model for data retrieval and compaction."
}

variable "reasoning_model" {
  type        = string
  default     = "gemini-2.5-pro"
  description = "Reasoning-tier Gemini model for coordination and itinerary synthesis."
}
