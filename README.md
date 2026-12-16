# Weather Concierge ADK Agent

A multi-agent **Weather.com 7-Day Forecast & Travel Concierge** built with the **Google Agent Development Kit (ADK)**. It retrieves live 7-day forecasts from `weather.com` for Houston, Los Angeles (LA), Miami, and New York (strictly sorted alphabetically), analyzes multi-city precipitation risks, enforces Human-in-the-Loop confirmation for external advisories, and implements full AgentOps observability, memory, guardrails, automated evaluations, and Terraform IaC.

## Architecture

```mermaid
flowchart TD
    U[User Request] --> P[Governance & Observability Plugin<br/>Guardrails, OTel Spans, PII Redaction, Intent/Outcome JSON Logs]
    P --> C[weather_concierge_coordinator<br/>Model: gemini-2.5-pro]
    C -->|Advisory Dispatch| HITL[dispatch_weather_travel_advisory<br/>HITL request_confirmation Gate]
    C -->|Delegate Workflow| SEQ[SequentialAgent: weather_concierge_pipeline]
    SEQ --> PAR[ParallelAgent: parallel_forecast_and_preferences]
    PAR --> W1[forecast_collector_agent<br/>Model: gemini-2.5-flash<br/>Tool: fetch_seven_day_forecast]
    PAR --> W2[preference_loader_agent<br/>Model: gemini-2.5-flash<br/>Tool: recall_user_travel_preferences]
    PAR --> AN[climate_risk_analyst_agent<br/>Model: gemini-2.5-flash<br/>Tool: compare_city_weather_outlooks]
    AN --> PL[itinerary_planner_agent<br/>Model: gemini-2.5-pro<br/>Schema: TravelItineraryOutput]
    C -->|After Turn| MEM[Async Background Memory Consolidation<br/>PIIRedactor -> MemoryService]
```

## AgentOps Code Review Matrix Mapping

| Category | Criterion | Implementation in This Repository |
| :--- | :--- | :--- |
| **1. Tool & Interface Design** | Comprehensive Tool Docstrings | [weather_tools.py](weather_concierge/tools/weather_tools.py), [advisory_tools.py](weather_concierge/tools/advisory_tools.py) |
| | Descriptive Naming | `fetch_seven_day_forecast`, `compare_city_weather_outlooks`, `recall_user_travel_preferences`, `dispatch_weather_travel_advisory` |
| | Explicit JSON Schemas | Strict Pydantic `BaseModel` schemas (`extra="forbid"`) in [schemas.py](weather_concierge/schemas.py) and `output_schema=TravelItineraryOutput` |
| | Guided Error Handling | `ToolErrorSchema` recovery guidance in [weather_tools.py](weather_concierge/tools/weather_tools.py) + `on_tool_error_callback` in [governance_plugin.py](weather_concierge/plugins/governance_plugin.py) |
| **2. Context & Memory** | Robust System Instructions | Explicit agent constitutions in [prompts.py](weather_concierge/prompts.py) |
| | History Compaction | `EventsCompactionConfig` (`LlmEventSummarizer`, sliding window + token threshold) and `ContextCacheConfig` in [agent.py](weather_concierge/agent.py) |
| | Persistent Session State | `DatabaseSessionService` (`sqlite+aiosqlite` / Cloud SQL) & `SqliteMemoryService` / `VertexAiMemoryBankService` in [session_store.py](weather_concierge/memory/session_store.py) |
| | Async Memory Operations | Non-blocking `asyncio.create_task` consolidation worker in [async_memory.py](weather_concierge/memory/async_memory.py) |
| **3. Orchestration & Logic** | Multi-Agent Patterns | `LlmAgent` Coordinator -> `SequentialAgent` -> `ParallelAgent` + specialist agents in [agent.py](weather_concierge/agent.py) |
| | Strategic Model Routing | `gemini-2.5-flash` for tool collection, risk scoring & compaction; `gemini-2.5-pro` for coordination & itinerary synthesis in [config.py](weather_concierge/config.py) and [agent.py](weather_concierge/agent.py) |
| | Guardrails & Policy Plugins | `GovernanceAndObservabilityPlugin(BasePlugin)` (`before_model_callback`, `after_model_callback`) in [governance_plugin.py](weather_concierge/plugins/governance_plugin.py) |
| | Human-in-the-Loop Hooks | `tool_context.request_confirmation(...)` + `ResumabilityConfig(is_resumable=True)` in [advisory_tools.py](weather_concierge/tools/advisory_tools.py) and [agent.py](weather_concierge/agent.py) |
| **4. Observability & Tracing** | Structured JSON Logging | `JsonLogFormatter` emitting single-line JSON logs in [logging_utils.py](weather_concierge/observability/logging_utils.py) |
| | Intent vs. Outcome Capture | `log_intent` (`before_tool_callback`) paired with `log_outcome` (`after_tool_callback` / `on_tool_error_callback`) |
| | Distributed Tracing | OpenTelemetry `TracerProvider` and span correlation (`trace_id`, `span_id`) in [tracing.py](weather_concierge/observability/tracing.py) |
| | PII Redaction | `PIIRedactor` with Google Cloud DLP `deidentify_content` + regex scrubber in [redactor.py](weather_concierge/observability/redactor.py) |
| **5. Infrastructure & CI/CD** | Automated Evaluation Suites | ADK golden evalset ([weather_concierge.evalset.json](evals/weather_concierge.evalset.json)), [run_golden_eval.py](evals/run_golden_eval.py), and CI in [.github/workflows/ci.yml](.github/workflows/ci.yml) |
| | Infrastructure as Code | Terraform provisioning Cloud Run, Secret Manager, Artifact Registry, GCS Eval bucket, and IAM in [infra/main.tf](infra/main.tf) |
| | Secure Secret Management | `SecretManagerServiceClient` resolution in [config.py](weather_concierge/config.py) and Secret Manager refs in [infra/main.tf](infra/main.tf) |

## Quickstart

### 1. Install Dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Configure credentials via environment or Google Cloud Secret Manager (see `.env.example`):

```bash
cp .env.example .env
# Export GOOGLE_API_KEY in your shell or enable SECRET_MANAGER_ENABLED=true with GCP_PROJECT_ID
```

### 2. Run the Standalone Weather.com CLI (No API Key Required)

```bash
python3 weather_forecast.py
```

### 3. Run with Google ADK CLI

Launch the ADK developer web UI:

```bash
adk web .
```

Run a single prompt from the terminal via ADK CLI:

```bash
adk run weather_concierge
```

Or run the persistent Python runner directly:

```bash
python3 -m weather_concierge.runner "Pull the 7 day forecast from weather.com for Houston, LA, New York, and Miami in alphabetical order."
```

### 4. Run Tests and Golden Evaluations

Run unit and architecture tests:

```bash
pytest -v
```

Run offline golden regression checks:

```bash
python3 evals/run_golden_eval.py
```

Run the ADK CLI evaluation suite against the golden dataset (requires `GOOGLE_API_KEY` or Vertex AI credentials):

```bash
adk eval weather_concierge evals/weather_concierge.evalset.json --config_file_path evals/test_config.json --print_detailed_results
```

### 5. Deploy Infrastructure with Terraform & ADK CLI

```bash
cd infra
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars with your GCP project ID and built container image
terraform init
terraform plan
terraform apply
```

Store your runtime API key in Secret Manager (never commit keys to Git):

```bash
printf '%s' "$GOOGLE_API_KEY" | gcloud secrets versions add weather-concierge-google-api-key --data-file=-
```

Or deploy directly with the ADK CLI:

```bash
adk deploy cloud_run --project="$GCP_PROJECT_ID" --region="us-central1" --service_name="weather-concierge-adk" weather_concierge
```
