"""Async ADK Runner entrypoint wiring persistent sessions, memory, tracing, and cleanup."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from google.adk.runners import Runner
from google.genai import types

from weather_concierge.agent import build_agent_app
from weather_concierge.config import AppSettings
from weather_concierge.memory import create_memory_service
from weather_concierge.memory import create_session_service
from weather_concierge.memory import flush_pending_memory_tasks
from weather_concierge.observability import get_tracer

logger = logging.getLogger("weather_concierge.runner")


async def run_query(
    prompt: str,
    *,
    user_id: str = "default_user",
    session_id: str = "default_session",
    ephemeral: bool = False,
) -> str:
    """Execute one user prompt through the ADK Runner with full tracing and persistence."""
    settings = AppSettings.from_env()
    app, _ = build_agent_app(settings)
    session_service = create_session_service(settings, ephemeral=ephemeral)
    memory_service = create_memory_service(settings, ephemeral=ephemeral)

    existing = await session_service.get_session(
        app_name=app.name,
        user_id=user_id,
        session_id=session_id,
    )
    if existing is None:
        await session_service.create_session(
            app_name=app.name,
            user_id=user_id,
            session_id=session_id,
        )

    runner = Runner(
        app=app,
        session_service=session_service,
        memory_service=memory_service,
    )

    tracer = get_tracer()
    final_chunks: list[str] = []
    with tracer.start_as_current_span("runner.invocation") as span:
        span.set_attribute("adk.app.name", app.name)
        span.set_attribute("adk.session.id", session_id)
        user_content = types.Content(
            role="user",
            parts=[types.Part(text=prompt)],
        )
        async for event in runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=user_content,
        ):
            if event.is_final_response() and event.content and event.content.parts:
                for part in event.content.parts:
                    if getattr(part, "text", None):
                        final_chunks.append(part.text)

    await flush_pending_memory_tasks()
    return "\n".join(final_chunks)


def cli_main(argv: list[str] | None = None) -> int:
    """Console entrypoint for running the Weather Concierge ADK agent."""
    parser = argparse.ArgumentParser(
        description="Run the Weather Concierge ADK multi-agent system."
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        default=(
            "Pull the 7 day forecast from weather.com for Houston, LA, New York, "
            "and Miami, listed in alphabetical order, with travel packing advice."
        ),
        help="User prompt sent to the coordinator agent.",
    )
    parser.add_argument("--user-id", default="traveler_01")
    parser.add_argument("--session-id", default="session_01")
    parser.add_argument("--ephemeral", action="store_true")
    args = parser.parse_args(argv)

    response_text = asyncio.run(
        run_query(
            args.prompt,
            user_id=args.user_id,
            session_id=args.session_id,
            ephemeral=args.ephemeral,
        )
    )
    sys.stdout.write(response_text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(cli_main())
