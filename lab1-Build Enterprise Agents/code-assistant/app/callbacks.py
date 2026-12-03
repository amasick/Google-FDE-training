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

"""Workflow callbacks for the Code Assist root."""

from collections.abc import Callable

from google.adk.agents.callback_context import CallbackContext


def capture_response_to_state(state_key: str) -> Callable:
    """Return an after_agent_callback that saves the agent's final text reply to state[state_key]."""

    async def _after_agent_callback(callback_context):
        events = callback_context.session.events or []
        for event in reversed(events):
            if getattr(event, "author", None) != callback_context.agent_name:
                continue
            parts = getattr(getattr(event, "content", None), "parts", None) or []
            texts = [
                part.text
                for part in parts
                if getattr(part, "text", None) and not getattr(part, "thought", False)
            ]
            if texts:
                callback_context.state[state_key] = "".join(texts)
                break
        return None

    return _after_agent_callback
