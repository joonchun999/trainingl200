"""Runtime configuration and Google Cloud Secret Manager secret resolution."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


class SecretRetrievalError(RuntimeError):
    """Raised when a required secret cannot be retrieved securely."""


def fetch_secret_from_gcp(
    project_id: str,
    secret_id: str,
    version_id: str = "latest",
    client: Any | None = None,
) -> str:
    """Retrieve a secret payload from Google Cloud Secret Manager.

    Args:
        project_id: Google Cloud project ID hosting the secret.
        secret_id: Secret resource ID inside Secret Manager.
        version_id: Secret version to access (defaults to ``latest``).
        client: Optional pre-instantiated ``SecretManagerServiceClient`` for testing.

    Returns:
        Decoded UTF-8 secret value.

    Raises:
        SecretRetrievalError: If the Secret Manager SDK is unavailable or access fails.
    """
    if not project_id or not secret_id:
        raise SecretRetrievalError(
            "Both project_id and secret_id are required to access Secret Manager."
        )

    if client is None:
        try:
            from google.cloud import secretmanager
        except ImportError as exc:
            raise SecretRetrievalError(
                "google-cloud-secret-manager is not installed."
            ) from exc
        client = secretmanager.SecretManagerServiceClient()

    resource_name = f"projects/{project_id}/secrets/{secret_id}/versions/{version_id}"
    try:
        response = client.access_secret_version(request={"name": resource_name})
        return response.payload.data.decode("utf-8").strip()
    except Exception as exc:
        raise SecretRetrievalError(
            f"Failed accessing Secret Manager resource '{resource_name}': {exc}"
        ) from exc


def resolve_secret(
    env_var: str,
    secret_id: str | None = None,
    project_id: str | None = None,
    use_secret_manager: bool = False,
    secret_client: Any | None = None,
) -> str | None:
    """Resolve a credential via Secret Manager first (when enabled), then environment.

    Never reads hardcoded secrets from source code.
    """
    if use_secret_manager and project_id and secret_id:
        return fetch_secret_from_gcp(
            project_id=project_id,
            secret_id=secret_id,
            client=secret_client,
        )

    value = os.environ.get(env_var, "").strip()
    return value or None


@dataclass(frozen=True)
class AppSettings:
    """Immutable application settings loaded from environment and Secret Manager."""

    app_name: str
    fast_model: str
    reasoning_model: str
    session_db_url: str
    gcp_project_id: str | None
    secret_manager_enabled: bool
    dlp_enabled: bool
    otel_service_name: str
    google_api_key: str | None
    advisory_webhook_secret: str | None

    @classmethod
    def from_env(cls, secret_client: Any | None = None) -> AppSettings:
        """Build application settings from environment variables and Secret Manager."""
        gcp_project_id = os.environ.get("GCP_PROJECT_ID", "").strip() or None
        sm_enabled = os.environ.get("SECRET_MANAGER_ENABLED", "false").lower() == "true"
        dlp_enabled = os.environ.get("DLP_ENABLED", "false").lower() == "true"

        api_key = resolve_secret(
            env_var="GOOGLE_API_KEY",
            secret_id=os.environ.get(
                "SECRET_NAME_API_KEY", "weather-concierge-google-api-key"
            ),
            project_id=gcp_project_id,
            use_secret_manager=sm_enabled,
            secret_client=secret_client,
        )
        webhook_secret = resolve_secret(
            env_var="WEATHER_ADVISORY_WEBHOOK_SECRET",
            secret_id=os.environ.get(
                "SECRET_NAME_WEBHOOK", "weather-concierge-webhook-secret"
            ),
            project_id=gcp_project_id,
            use_secret_manager=sm_enabled,
            secret_client=secret_client,
        )

        if api_key and not os.environ.get("GOOGLE_API_KEY"):
            os.environ["GOOGLE_API_KEY"] = api_key

        return cls(
            app_name=os.environ.get("ADK_APP_NAME", "weather_concierge"),
            fast_model=os.environ.get("FAST_MODEL", "gemini-2.5-flash"),
            reasoning_model=os.environ.get("REASONING_MODEL", "gemini-2.5-pro"),
            session_db_url=os.environ.get(
                "SESSION_DB_URL", "sqlite+aiosqlite:///./data/weather_concierge.db"
            ),
            gcp_project_id=gcp_project_id,
            secret_manager_enabled=sm_enabled,
            dlp_enabled=dlp_enabled,
            otel_service_name=os.environ.get(
                "OTEL_SERVICE_NAME", "weather-concierge-adk"
            ),
            google_api_key=api_key,
            advisory_webhook_secret=webhook_secret,
        )
