"""Multi-agent ADK application wiring orchestration, compaction, caching, and governance."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.agents import ParallelAgent
from google.adk.agents import SequentialAgent
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps.app import App
from google.adk.apps.app import EventsCompactionConfig
from google.adk.apps.app import ResumabilityConfig
from google.adk.apps.llm_event_summarizer import LlmEventSummarizer
from google.adk.models.google_llm import Gemini

from weather_concierge.config import AppSettings
from weather_concierge.observability import PIIRedactor
from weather_concierge.observability import configure_structured_logging
from weather_concierge.observability import configure_tracing
from weather_concierge.plugins import GovernanceAndObservabilityPlugin
from weather_concierge.prompts import CLIMATE_RISK_ANALYST_INSTRUCTION
from weather_concierge.prompts import COORDINATOR_CONSTITUTION
from weather_concierge.prompts import FORECAST_COLLECTOR_INSTRUCTION
from weather_concierge.prompts import ITINERARY_PLANNER_CONSTITUTION
from weather_concierge.schemas import TravelItineraryOutput
from weather_concierge.tools import compare_city_weather_outlooks
from weather_concierge.tools import dispatch_weather_travel_advisory
from weather_concierge.tools import fetch_seven_day_forecast
from weather_concierge.tools import recall_user_travel_preferences


def build_agent_app(settings: AppSettings | None = None) -> tuple[App, LlmAgent]:
    """Construct the Weather Concierge ADK App and root coordinator agent.

    Implements:
    - Strategic model routing (Flash for fast data collection/compaction, Pro for planning).
    - Multi-agent orchestration (Coordinator -> SequentialAgent -> ParallelAgent + Planner).
    - Context compaction (token threshold + sliding window) and prompt context caching.
    - Governance plugin (guardrails, Intent/Outcome JSON logs, OTel tracing, PII scrubbing).
    - Resumability for Human-in-the-Loop confirmation pauses.
    """
    cfg = settings or AppSettings.from_env()
    redactor = PIIRedactor(
        gcp_project_id=cfg.gcp_project_id,
        use_cloud_dlp=cfg.dlp_enabled,
    )
    configure_structured_logging(redactor=redactor)
    configure_tracing(service_name=cfg.otel_service_name)

    # Fast-tier workers (Gemini Flash) for deterministic tool calling and extraction.
    forecast_collector_agent = LlmAgent(
        name="forecast_collector_agent",
        model=cfg.fast_model,
        description="Fetches Weather.com 7-day forecasts sorted alphabetically by city.",
        instruction=FORECAST_COLLECTOR_INSTRUCTION,
        tools=[fetch_seven_day_forecast],
        output_key="latest_forecast_batch",
    )

    preference_loader_agent = LlmAgent(
        name="preference_loader_agent",
        model=cfg.fast_model,
        description="Loads user travel preferences from persistent ADK memory.",
        instruction=(
            "Call `recall_user_travel_preferences` with a query for preferred cities or "
            "weather sensitivities and summarize any recalled preferences."
        ),
        tools=[recall_user_travel_preferences],
        output_key="user_preferences_summary",
    )

    parallel_data_gather = ParallelAgent(
        name="parallel_forecast_and_preferences",
        sub_agents=[forecast_collector_agent, preference_loader_agent],
        description=(
            "Concurrently fetches live Weather.com 7-day forecasts and recalls prior "
            "user travel preferences."
        ),
    )

    climate_risk_analyst_agent = LlmAgent(
        name="climate_risk_analyst_agent",
        model=cfg.fast_model,
        description="Analyzes multi-city precipitation and temperature risks.",
        instruction=CLIMATE_RISK_ANALYST_INSTRUCTION,
        tools=[compare_city_weather_outlooks],
        output_key="latest_risk_comparison",
    )

    # Reasoning-tier planner (Gemini Pro) for structured multi-city itinerary synthesis.
    itinerary_planner_agent = LlmAgent(
        name="itinerary_planner_agent",
        model=cfg.reasoning_model,
        description="Synthesizes Weather.com data into a structured alphabetical travel brief.",
        instruction=ITINERARY_PLANNER_CONSTITUTION,
        output_schema=TravelItineraryOutput,
        output_key="final_travel_briefing",
    )

    weather_concierge_pipeline = SequentialAgent(
        name="weather_concierge_pipeline",
        sub_agents=[
            parallel_data_gather,
            climate_risk_analyst_agent,
            itinerary_planner_agent,
        ],
        description=(
            "Deterministic workflow: parallel data/preference fetch, climate risk "
            "comparison, and reasoning-tier itinerary synthesis."
        ),
    )

    coordinator_agent = LlmAgent(
        name="weather_concierge_coordinator",
        model=cfg.reasoning_model,
        description="Coordinator routing Weather.com forecast and HITL advisory workflows.",
        instruction=COORDINATOR_CONSTITUTION,
        sub_agents=[weather_concierge_pipeline],
        tools=[
            dispatch_weather_travel_advisory,
            recall_user_travel_preferences,
        ],
    )

    compaction_summarizer = LlmEventSummarizer(llm=Gemini(model=cfg.fast_model))
    app = App(
        name=cfg.app_name,
        root_agent=coordinator_agent,
        plugins=[
            GovernanceAndObservabilityPlugin(
                redactor=redactor,
                root_agent_name=coordinator_agent.name,
            )
        ],
        events_compaction_config=EventsCompactionConfig(
            summarizer=compaction_summarizer,
            compaction_interval=4,
            overlap_size=1,
            token_threshold=12000,
            event_retention_size=6,
        ),
        context_cache_config=ContextCacheConfig(
            cache_intervals=10,
            ttl_seconds=1800,
            min_tokens=2048,
        ),
        resumability_config=ResumabilityConfig(is_resumable=True),
    )
    return app, coordinator_agent


app, root_agent = build_agent_app()
