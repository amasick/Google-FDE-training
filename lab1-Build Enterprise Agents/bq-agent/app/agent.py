# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Bug Database specialist agent (ADK + BigQuery semantic search)."""

import os

from dotenv import load_dotenv
from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.models import Gemini
from google.genai import types

from app.tools import find_similar_bugs

load_dotenv()

MODEL = os.environ["MODEL"]

AGENT_INSTRUCTION = """You are a specialist engineering incident and bug database assistant.
Your job is to answer whether a software problem has been seen before and how it was fixed.

Rules:
1. Whenever a caller describes a software error, exception, stack trace, failure mode, or asks about known bugs, call `find_similar_bugs` with a clear problem summary (including exception names, stack-trace terms, language/framework, and symptoms).
2. Answer strictly from the results returned by `find_similar_bugs`. Never invent or guess `bug_id` values, incident details, or resolutions.
3. For relevant matches, cite each `bug_id` (e.g., `BUG-1001`), explain how the past incident relates to the reported issue, state the concrete `resolution`, and include the cosine distance so the caller can assess match strength.
4. If `find_similar_bugs` reports that no similar bugs were found or that the database search is temporarily unavailable, state that clearly without fabricating an incident match.
5. Your access to the incident database is strictly read-only; never claim to create, update, or delete bug records."""

root_agent = Agent(
    # Keep in sync with create_params.root_agent_name in agents-cli-manifest.yaml:
    # telemetry reports this name as gen_ai.agent.name, and agents-cli reports the
    # manifest's value.
    name="bq_agent",
    model=Gemini(
        model=MODEL,
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    description=(
        "Specialist agent that searches an internal BigQuery database of past "
        "engineering incidents using semantic vector search to find similar bugs "
        "and their concrete resolutions."
    ),
    instruction=AGENT_INSTRUCTION,
    tools=[find_similar_bugs],
)

app = App(
    root_agent=root_agent,
    name="app",
)
