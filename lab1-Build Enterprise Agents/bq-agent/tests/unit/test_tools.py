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

"""Unit tests for bq-agent tools and configuration."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app import agent as agent_module
from app.tools import find_similar_bugs


def test_empty_query_returns_prompt() -> None:
    """Empty or whitespace-only queries return a helpful message without raising."""
    result = find_similar_bugs("   ")
    assert "non-empty" in result.lower()


def test_invalid_table_config_returns_graceful_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Invalid BUGS_TABLE values degrade gracefully without executing SQL."""
    monkeypatch.setenv("BUGS_TABLE", "bad; DROP TABLE x")
    result = find_similar_bugs("FastAPI 500 error")
    assert "temporarily unavailable" in result.lower()


def test_find_similar_bugs_returns_formatted_matches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valid queries embed in BUGS_REGION, run VECTOR_SEARCH, and format matches."""
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-proj")
    monkeypatch.setenv("BUGS_REGION", "us-central1")
    monkeypatch.setenv("BUGS_TABLE", "code_assist_bugs.known_bugs")
    monkeypatch.setenv("EMBEDDING_MODEL", "text-embedding-004")

    mock_genai = MagicMock()
    mock_genai.models.embed_content.return_value = SimpleNamespace(
        embeddings=[SimpleNamespace(values=[0.1, 0.2, 0.3])]
    )

    mock_rows = [
        {
            "bug_id": "BUG-1001",
            "title": "FastAPI 500 on startup",
            "description": "PydanticUserError after dependency bump",
            "resolution": "Migrate models to Pydantic v2",
            "distance": 0.0,
        },
        {
            "bug_id": "BUG-1002",
            "title": "KeyError on startup",
            "description": "Missing env var",
            "resolution": "Use os.environ.get",
            "distance": 0.42,
        },
    ]
    mock_bq = MagicMock()
    mock_bq.query.return_value.result.return_value = mock_rows

    with (
        patch("app.tools._get_genai_client", return_value=mock_genai) as get_genai,
        patch("app.tools._get_bq_client", return_value=mock_bq) as get_bq,
    ):
        result = find_similar_bugs("FastAPI 500 startup")

    get_genai.assert_called_once_with(project="test-proj", location="us-central1")
    mock_genai.models.embed_content.assert_called_once_with(
        model="text-embedding-004", contents="FastAPI 500 startup"
    )
    get_bq.assert_called_once_with(project="test-proj", location="us-central1")

    sql, kwargs = mock_bq.query.call_args[0][0], mock_bq.query.call_args[1]
    assert "VECTOR_SEARCH(" in sql
    assert "distance_type => 'COSINE'" in sql
    assert "top_k => 3" in sql
    assert "ORDER BY distance ASC" in sql
    assert "`test-proj.code_assist_bugs.known_bugs`" in sql
    params = kwargs["job_config"].query_parameters
    assert len(params) == 1
    assert params[0].name == "query_vector"
    assert params[0].array_type == "FLOAT64"
    assert params[0].values == [0.1, 0.2, 0.3]

    assert "BUG-1001" in result
    assert "0.0000" in result
    assert "Migrate models to Pydantic v2" in result
    assert "BUG-1002" in result
    assert "0.4200" in result


def test_find_similar_bugs_no_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    """Empty VECTOR_SEARCH results return a clear no-matches message."""
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-proj")
    mock_genai = MagicMock()
    mock_genai.models.embed_content.return_value = SimpleNamespace(
        embeddings=[SimpleNamespace(values=[0.5, 0.6])]
    )
    mock_bq = MagicMock()
    mock_bq.query.return_value.result.return_value = []

    with (
        patch("app.tools._get_genai_client", return_value=mock_genai),
        patch("app.tools._get_bq_client", return_value=mock_bq),
    ):
        result = find_similar_bugs("unheard of bug")

    assert "no similar bugs found" in result.lower()


def test_embedding_failure_graceful_degradation() -> None:
    """Embedding errors return a degradation string instead of raising."""
    mock_genai = MagicMock()
    mock_genai.models.embed_content.side_effect = RuntimeError("Vertex AI down")

    with patch("app.tools._get_genai_client", return_value=mock_genai):
        result = find_similar_bugs("FastAPI crash")

    assert "temporarily unavailable" in result.lower()


def test_empty_embedding_graceful_degradation() -> None:
    """Empty embedding responses return a degradation string instead of raising."""
    mock_genai = MagicMock()
    mock_genai.models.embed_content.return_value = SimpleNamespace(embeddings=[])

    with patch("app.tools._get_genai_client", return_value=mock_genai):
        result = find_similar_bugs("FastAPI crash")

    assert "temporarily unavailable" in result.lower()


def test_bigquery_failure_graceful_degradation() -> None:
    """BigQuery errors return a degradation string instead of raising."""
    mock_genai = MagicMock()
    mock_genai.models.embed_content.return_value = SimpleNamespace(
        embeddings=[SimpleNamespace(values=[0.1, 0.2])]
    )
    mock_bq = MagicMock()
    mock_bq.query.side_effect = RuntimeError("BigQuery timeout")

    with (
        patch("app.tools._get_genai_client", return_value=mock_genai),
        patch("app.tools._get_bq_client", return_value=mock_bq),
    ):
        result = find_similar_bugs("FastAPI crash")

    assert "temporarily unavailable" in result.lower()


def test_agent_config_loaded_from_env() -> None:
    """Agent reads model from config and preserves scaffolded names."""
    assert agent_module.root_agent.name == "bq_agent"
    assert agent_module.app.name == "app"
    assert agent_module.MODEL == "gemini-3.5-flash"
