# Lab 5: [FDE] Observe and Secure a Multi-Agent System: Challenge Lab (APEX014)

Project `qwiklabs-gcp-01-cc7547f546dd`. Final lab score: 100/100.

## Goal
Add an observability and security layer to the multi-agent system from the "Build Enterprise Agents" lab:
`github_agent` on Agent Runtime (reaches an external GitHub MCP server for its tools) and `salesforce_agent` on Cloud Run, talking over the Agent2Agent (A2A) protocol.
The layer: distributed tracing, registry registration so the platform can discover every agent and the MCP server, an Agent Topology view, and fleet inventory/posture/threat review in Security Command Center (SCC) AI Protection.

## What was done
- Distributed tracing turned on for the agents. The service identities hold `roles/cloudtrace.agent` and `roles/telemetry.tracesWriter`, plus `roles/logging.logWriter`.
- Registry registration: `salesforce-agent` and the GitHub MCP server (`github-mcp`) registered so they are discoverable alongside the Agent Runtime agent.
- Discovery Engine invoker permission granted to the identity that needs to call it.
- Remediation / Task 9 (restore least privilege): the broad `roles/editor` grant was removed. The remaining roles are `roles/aiplatform.user`, `roles/cloudtrace.agent`, `roles/logging.logWriter` and `roles/telemetry.tracesWriter`. The script printed "OK: roles/editor removed".
- Agent Topology graph and SCC AI Protection (inventory, posture, threats) reviewed in the console.

## Contents
- `github-agent/` is the GitHub specialist (Agent Runtime, MCP tools).
- `salesforce-agent/` is the Salesforce specialist (Cloud Run, A2A, client-credentials OAuth, Memory Bank).

## Not included
`.env`, `.venv`, `.terraform` and tfstate are excluded. No credentials are committed. Recreate each `.env` from `.env.example`.
