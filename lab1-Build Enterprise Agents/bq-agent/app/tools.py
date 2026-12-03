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

"""Read-only BigQuery semantic search tools for bq-agent."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Mapping
from typing import Any

from google import genai
from google.cloud import bigquery

logger = logging.getLogger(__name__)

_TABLE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+){1,2}$")


def _get_genai_client(project: str | None, location: str) -> genai.Client:
    """Create a Vertex AI GenAI client in the target embedding region."""
    return genai.Client(vertexai=True, project=project, location=location)


def _get_bq_client(project: str | None, location: str) -> bigquery.Client:
    """Create a BigQuery client pinned to the bug table's region."""
    return bigquery.Client(project=project, location=location)


def _row_field(row: Any, field: str) -> Any:
    """Read a field from either a BigQuery Row or a Mapping/object."""
    if isinstance(row, Mapping):
        return row[field]
    return getattr(row, field)


def find_similar_bugs(query: str) -> str:
    """Search past engineering incidents in BigQuery by semantic similarity.

    Args:
        query: Free-text description of the software problem (error message,
            key stack-trace terms, language/framework, and observed symptoms).

    Returns:
        Formatted top-3 matching incidents ordered by ascending cosine distance
        (each with bug_id, title, description, resolution, and cosine distance),
        a "No similar bugs found." message when empty, or a graceful degradation
        message if search is temporarily unavailable.
    """
    if not isinstance(query, str) or not query.strip():
        return (
            "Please provide a non-empty problem description "
            "(error message, stack trace, or symptom) to search."
        )

    project = os.getenv("GOOGLE_CLOUD_PROJECT") or None
    region = os.getenv("BUGS_REGION", "us-central1")
    embedding_model = os.getenv("EMBEDDING_MODEL", "text-embedding-004")
    table_id = os.getenv("BUGS_TABLE", "code_assist_bugs.known_bugs")

    if not _TABLE_NAME_RE.match(table_id):
        logger.warning("Invalid BUGS_TABLE configuration: %s", table_id)
        return (
            "Bug database search is temporarily unavailable "
            "(invalid table configuration)."
        )

    full_table = (
        f"{project}.{table_id}" if (project and table_id.count(".") == 1) else table_id
    )

    try:
        genai_client = _get_genai_client(project=project, location=region)
        emb_response = genai_client.models.embed_content(
            model=embedding_model,
            contents=query.strip(),
        )
        embeddings = getattr(emb_response, "embeddings", None) or []
        raw_values = getattr(embeddings[0], "values", None) if embeddings else None
        vector = [float(v) for v in raw_values] if raw_values else []
        if not vector:
            logger.warning("Embedding model %s returned no values.", embedding_model)
            return (
                "Bug database search is temporarily unavailable "
                "(query embedding returned empty)."
            )
    except Exception as exc:
        logger.warning("Failed to embed bug query: %s", exc)
        return (
            "Bug database search is temporarily unavailable "
            f"(embedding service error: {exc})."
        )

    sql = f"""
    SELECT
        base.bug_id,
        base.title,
        base.description,
        base.resolution,
        distance
    FROM VECTOR_SEARCH(
        TABLE `{full_table}`,
        'description_embedding',
        (SELECT @query_vector AS query_embedding),
        top_k => 3,
        distance_type => 'COSINE'
    )
    ORDER BY distance ASC
    """

    try:
        bq_client = _get_bq_client(project=project, location=region)
        job_config = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ArrayQueryParameter("query_vector", "FLOAT64", vector)
            ]
        )
        rows = list(bq_client.query(sql, job_config=job_config).result())
    except Exception as exc:
        logger.warning("BigQuery VECTOR_SEARCH failed: %s", exc)
        return (
            f"Bug database search is temporarily unavailable (BigQuery error: {exc})."
        )

    if not rows:
        return "No similar bugs found."

    matches: list[str] = []
    for idx, row in enumerate(rows, start=1):
        bug_id = _row_field(row, "bug_id")
        title = _row_field(row, "title")
        description = _row_field(row, "description")
        resolution = _row_field(row, "resolution")
        distance = float(_row_field(row, "distance"))
        matches.append(
            f"Match {idx}:\n"
            f"- bug_id: {bug_id}\n"
            f"- title: {title}\n"
            f"- cosine_distance: {distance:.4f}\n"
            f"- description: {description}\n"
            f"- resolution: {resolution}"
        )
    return "\n\n".join(matches)
