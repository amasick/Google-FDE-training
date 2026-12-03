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

"""Idempotently provision the Vertex AI Memory Bank for the Salesforce agent.

Reuses an existing Memory Bank (an Agent Engine resource) that has the configured
display name, or creates one with the default configuration (generation model
defaults to gemini-3.5-flash; similarity search to text-embedding-005). Prints the
MEMORY_BANK_ID to put in .env / deploy env vars.

Run once, out of band:
    GOOGLE_CLOUD_PROJECT=your-gcp-project-id \
        uv run python scripts/create_memory_bank.py

Uses ADC. Memory Bank uses a regional endpoint, so the location defaults to
"us-central1"; the global endpoint's memories subresource returns 404. Override
with MEMORY_BANK_LOCATION for a different region.
"""

import os

import vertexai

DISPLAY_NAME = os.environ.get("MEMORY_BANK_DISPLAY_NAME", "salesforce-agent-memory")
PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT")
LOCATION = os.environ.get("MEMORY_BANK_LOCATION", "us-central1")


def main() -> None:
    if not PROJECT:
        raise SystemExit("Set GOOGLE_CLOUD_PROJECT.")

    client = vertexai.Client(project=PROJECT, location=LOCATION)

    # Reuse an existing Memory Bank with this display name if present (idempotent).
    import os as _os
    import time as _time
    import google.auth as _gauth
    from google.auth.transport.requests import AuthorizedSession as _AuthorizedSession

    _display = DISPLAY_NAME
    _creds, _default_project = _gauth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    _project = _os.environ.get("GOOGLE_CLOUD_PROJECT") or _default_project
    _location = _os.environ.get("MEMORY_BANK_LOCATION", "us-central1")
    _base = f"https://{_location}-aiplatform.googleapis.com/v1beta1"
    _parent = f"projects/{_project}/locations/{_location}"
    _session = _AuthorizedSession(_creds)

    def _find():
        token = None
        while True:
            r = _session.get(f"{_base}/{_parent}/reasoningEngines", params={"pageToken": token} if token else None)
            r.raise_for_status()
            data = r.json()
            for eng in data.get("reasoningEngines", []):
                if eng.get("displayName") == _display:
                    return eng["name"]
            token = data.get("nextPageToken")
            if not token:
                return None

    _name = _find()
    if _name:
        print(f"Memory Bank '{_display}' already exists (found): {_name}")
    else:
        print(f"Memory Bank '{_display}' not found - creating it...")
        r = _session.post(f"{_base}/{_parent}/reasoningEngines", json={"displayName": _display})
        r.raise_for_status()
        op = r.json()
        while not op.get("done"):
            _time.sleep(5)
            op = _session.get(f"{_base}/{op['name']}").json()
        if "error" in op:
            raise SystemExit(f"Create failed: {op['error']}")
        _name = _find()
        print(f"Created Memory Bank '{_display}': {_name}")
    print("MEMORY_BANK_ID=" + _name.split("/")[-1])


if __name__ == "__main__":
    main()
