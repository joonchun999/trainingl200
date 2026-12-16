"""Architecture tests verifying ADK hierarchy, routing, compaction, sessions, and secrets."""

from __future__ import annotations

import os
from types import SimpleNamespace
import unittest
from unittest import mock

from google.adk.agents import ParallelAgent
from google.adk.agents import SequentialAgent
from google.adk.sessions import DatabaseSessionService

from weather_concierge.agent import build_agent_app
from weather_concierge.config import AppSettings
from weather_concierge.memory.session_store import create_session_service


class AgentArchitectureTest(unittest.TestCase):
    """Validate AgentOps architecture wiring against grading criteria."""

    def test_multi_agent_hierarchy_model_routing_and_compaction(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "FAST_MODEL": "gemini-2.5-flash",
                "REASONING_MODEL": "gemini-2.5-pro",
                "SECRET_MANAGER_ENABLED": "false",
            },
            clear=False,
        ):
            settings = AppSettings.from_env()
            app, root_agent = build_agent_app(settings)

        self.assertEqual(root_agent.model, "gemini-2.5-pro")
        self.assertEqual(len(root_agent.sub_agents), 1)

        pipeline = root_agent.sub_agents[0]
        self.assertIsInstance(pipeline, SequentialAgent)
        self.assertEqual(len(pipeline.sub_agents), 3)

        parallel = pipeline.sub_agents[0]
        self.assertIsInstance(parallel, ParallelAgent)
        for worker in parallel.sub_agents:
            self.assertEqual(worker.model, "gemini-2.5-flash")

        analyst = pipeline.sub_agents[1]
        planner = pipeline.sub_agents[2]
        self.assertEqual(analyst.model, "gemini-2.5-flash")
        self.assertEqual(planner.model, "gemini-2.5-pro")
        self.assertIsNotNone(planner.output_schema)

        self.assertIsNotNone(app.events_compaction_config)
        self.assertEqual(app.events_compaction_config.compaction_interval, 4)
        self.assertEqual(app.events_compaction_config.token_threshold, 12000)
        self.assertIsNotNone(app.context_cache_config)
        self.assertTrue(app.resumability_config.is_resumable)
        self.assertEqual(len(app.plugins), 1)

    def test_secret_manager_resolution_with_mock_client(self) -> None:
        fake_client = mock.MagicMock()
        fake_client.access_secret_version.return_value = SimpleNamespace(
            payload=SimpleNamespace(data=b"resolved-from-secret-manager")
        )
        with mock.patch.dict(
            os.environ,
            {
                "GCP_PROJECT_ID": "demo-project",
                "SECRET_MANAGER_ENABLED": "true",
                "GOOGLE_API_KEY": "",
            },
            clear=False,
        ):
            settings = AppSettings.from_env(secret_client=fake_client)

        self.assertEqual(settings.google_api_key, "resolved-from-secret-manager")
        fake_client.access_secret_version.assert_called()

    def test_persistent_database_session_service(self) -> None:
        settings = AppSettings(
            app_name="weather_concierge",
            fast_model="gemini-2.5-flash",
            reasoning_model="gemini-2.5-pro",
            session_db_url="sqlite+aiosqlite:///:memory:",
            gcp_project_id=None,
            secret_manager_enabled=False,
            dlp_enabled=False,
            otel_service_name="test-otel",
            google_api_key=None,
            advisory_webhook_secret=None,
        )
        service = create_session_service(settings, ephemeral=False)
        self.assertIsInstance(service, DatabaseSessionService)


if __name__ == "__main__":
    unittest.main()
