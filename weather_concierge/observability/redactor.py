"""PII and credential redaction pipeline with Google Cloud DLP integration and regex fallback."""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "EMAIL_ADDRESS",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ),
    (
        "PHONE_NUMBER",
        re.compile(r"(?<!\d)(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}(?!\d)"),
    ),
    (
        "SSN",
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    ),
    (
        "API_KEY",
        re.compile(r"\b(?:AIza[0-9A-Za-z_-]{20,}|ghp_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z]{16,})\b"),
    ),
    (
        "BEARER_TOKEN",
        re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{12,}\b"),
    ),
    (
        "CREDIT_CARD",
        re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"),
    ),
)

_DLP_INFO_TYPES = (
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "US_SOCIAL_SECURITY_NUMBER",
    "CREDIT_CARD_NUMBER",
)


class PIIRedactor:
    """Scrubs sensitive PII and credentials before logs or long-term memory persistence."""

    def __init__(
        self,
        *,
        gcp_project_id: str | None = None,
        use_cloud_dlp: bool = False,
        dlp_client: Any | None = None,
    ) -> None:
        self._gcp_project_id = gcp_project_id
        self._use_cloud_dlp = bool(use_cloud_dlp and gcp_project_id)
        self._dlp_client = dlp_client

    def redact_text(self, text: str) -> str:
        """Redact PII and secrets from a string using Cloud DLP (when enabled) and regex rules."""
        if not text:
            return text

        scrubbed = text
        if self._use_cloud_dlp:
            scrubbed = self._redact_with_dlp(scrubbed)

        for label, pattern in _PII_PATTERNS:
            scrubbed = pattern.sub(f"[REDACTED_{label}]", scrubbed)
        return scrubbed

    def redact_value(self, value: Any) -> Any:
        """Recursively redact strings inside dicts, lists, and tuples."""
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, dict):
            return {str(k): self.redact_value(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.redact_value(item) for item in value]
        if isinstance(value, tuple):
            return [self.redact_value(item) for item in value]
        return value

    def _redact_with_dlp(self, text: str) -> str:
        """Invoke Google Cloud DLP deidentify_content API, falling back cleanly on error."""
        try:
            client = self._dlp_client
            if client is None:
                from google.cloud import dlp_v2

                client = dlp_v2.DlpServiceClient()
                self._dlp_client = client

            parent = f"projects/{self._gcp_project_id}/locations/global"
            inspect_config = {
                "info_types": [{"name": name} for name in _DLP_INFO_TYPES]
            }
            deidentify_config = {
                "info_type_transformations": {
                    "transformations": [
                        {
                            "primitive_transformation": {
                                "replace_with_info_type_config": {}
                            }
                        }
                    ]
                }
            }
            response = client.deidentify_content(
                request={
                    "parent": parent,
                    "deidentify_config": deidentify_config,
                    "inspect_config": inspect_config,
                    "item": {"value": text},
                }
            )
            return str(response.item.value)
        except Exception as exc:
            logger.debug("Cloud DLP unavailable, using deterministic regex fallback: %s", exc)
            return text
