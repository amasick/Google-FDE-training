# Lab 1 - Build Enterprise Agents (APEX012)

**Google Cloud Skills Boost / Qwiklabs - Forward Deployed Engineer (FDE) track**

Build a multi-agent **Code Assist** system on Google Cloud. A root agent takes a production error, fans it out in parallel to five specialist agents that talk to each other over the **A2A (Agent2Agent)** protocol, merges their findings, and answers with one cited fix. The root agent is published to **Gemini Enterprise** and keeps per-user long-term memory in **Vertex AI Memory Bank**.

| | |
|---|---|
| Date | 2026-12-03 |
| Project | `qwiklabs-gcp-04-ff60a64007b9` (number `434200644331`) |
| Region | `us-central1` (model location `global`) |
| Model | `gemini-3.5-flash` |
| Framework | Agent Development Kit (ADK 2.0) + `agents-cli` |
| Status | All 8 tasks completed and passed "Check my progress" |

---

## 1. Architecture

```
                         Gemini Enterprise (web app, Google Identity)
                                       |
                                       v
                  code-assistant  (root agent, ADK 2.0 Workflow)
                  deployed on Agent Runtime (Vertex AI reasoning engine)
                                       |
                              START -> query_extractor
                                       |   (fan-out, in parallel)
      +-------------+-------------+----+--------+---------------+
      |             |             |             |               |
manual_search   github_agent  stackexchange  salesforce_agent  bug_db_agent
(Vertex AI      (A2A)         _agent (A2A)   (A2A)             (A2A)
 Search +       Agent Runtime  Cloud Run     Cloud Run          GKE Autopilot
 Developer      + GitHub MCP   (public)      + Memory Bank      + BigQuery
 Knowledge MCP                               (Workload Identity)
 + Skill Registry)
      |             |             |             |               |
      +-------------+-------------+----+--------+---------------+
                                       |
                                  merge (JoinNode)
                                       |
                                  synthesizer  ->  one cited fix
```

| Component | Runtime | Purpose |
|---|---|---|
| `code-assistant` | Agent Runtime (Vertex AI) | Root ADK 2.0 `Workflow`: query_extractor -> parallel specialists -> merge -> synthesizer |
| `manual_search_agent` | in-process | Searches the engineering handbook (Vertex AI Search datastore `code-manuals-datastore`) and Google docs through the Developer Knowledge MCP server, guided by a skill from the Skill Registry |
| `github-agent` | Agent Runtime (Vertex AI) | Searches GitHub repos, issues and PRs through the GitHub MCP server |
| `stackexchange-agent` | Cloud Run (public) | Searches Stack Exchange for community answers |
| `bq-agent` (Bug DB) | GKE Autopilot | Answers "have we seen this bug before?" from a BigQuery bug database |
| `salesforce-agent` | Cloud Run (public) + Memory Bank | Looks up Salesforce records, remembers each user's preferences across sessions |

Every specialist exposes an **A2A agent card** at `/.well-known/agent-card.json`; the root agent reads these cards through `RemoteA2aAgent`.

---

## 2. Repository layout

```
lab1-Build Enterprise Agents/
  README.md
  github-agent/          Task 2  - GitHub MCP specialist
  stackexchange-agent/   Task 3  - Stack Exchange specialist (Cloud Run)
  bq-agent/              Task 4  - Bug DB specialist (GKE, generated with the Antigravity CLI)
  code-assistant/        Tasks 5, 6, 8 - root agent, callbacks, auth, skill publisher
  salesforce-agent/      Tasks 7, 8 - Salesforce specialist + Memory Bank script
```

Secrets are **not** committed: `.env` files, virtualenvs, keys and Terraform state are excluded.

---

## 3. Task walkthrough

### Task 1 - Prepare the environment and the code-manuals datastore

**Goal:** get the lab code, tooling and the knowledge store the `manual_search` agent will query.

```bash
gcloud auth login
gcloud storage cp -r "gs://${PROJECT_ID}-bucket/agents" ~/
gcloud storage cp "gs://${PROJECT_ID}-bucket/settings.json" ~/.vscode/
uv tool install google-agents-cli          # agents-cli
agents-cli info
gcloud auth application-default login      # ADC for local runs
```

Then a Vertex AI Search (Discovery Engine) datastore was created and loaded with the handbook documents:

```bash
# create datastore
POST https://discoveryengine.googleapis.com/v1/projects/${PROJECT_ID}/locations/global/collections/default_collection/dataStores?dataStoreId=code-manuals-datastore
# import documents
POST .../dataStores/code-manuals-datastore/branches/0/documents:import
     {"reconciliationMode":"INCREMENTAL","gcsSource":{"inputUris":["gs://${PROJECT_ID}-bucket/code_manuals/*"],"dataSchema":"content"}}
```

The import is retried until the datastore is ready (HTTP 200).

### Task 2 - GitHub agent (MCP toolset) on Agent Runtime

**Goal:** give an agent real GitHub tools through the hosted GitHub MCP server and deploy it as an A2A agent.

The TODO in `github-agent/app/agent.py` was an MCP toolset:

```python
github_mcp_toolset = McpToolset(
    connection_params=StreamableHTTPConnectionParams(
        url=GITHUB_MCP_URL,                                   # https://api.githubcopilot.com/mcp/
        headers={"Authorization": f"Bearer {GITHUB_TOKEN}"},  # classic PAT, repo + read:org
    ),
    tool_filter=GITHUB_TOOL_FILTER,                           # limits which GitHub tools the agent can call
)
```

Deploy and test:

```bash
agents-cli deploy --project "$PROJECT_ID" --no-confirm-project --no-wait \
  --update-env-vars "$(grep -v '^#' .env | grep -v '^$' | grep -v '^GOOGLE_CLOUD_PROJECT' | paste -sd,)"
agents-cli deploy --status        # prints the agent card URL when ready
agents-cli run --url "$GITHUB_ENGINE_URL" --mode adk "Find the google/adk-python repository"
```

Result: reasoning engine `7903315144099233792`, card at
`https://us-central1-aiplatform.googleapis.com/reasoningEngines/v1/projects/434200644331/locations/us-central1/reasoningEngines/7903315144099233792/api/a2a/app/.well-known/agent-card.json`.
The PAT lives only in the agent's `.env` / deployment env vars.

### Task 3 - Stack Exchange agent on Cloud Run

**Goal:** finish an ADK workflow agent and make its A2A server advertise the right interfaces.

- `app/agent.py`: a one-node graph `START -> search -> END`.
- `app/server.py`: the empty `supported_interfaces` list was filled with both A2A JSON-RPC versions so old and new clients can connect:

```python
supported_interfaces=[
    AgentInterface(url=rpc_url, protocol_binding="JSONRPC", protocol_version="1.0"),
    AgentInterface(url=rpc_url, protocol_binding="JSONRPC", protocol_version="0.3"),
]
```

```bash
gcloud builds submit --tag "${REGION}-docker.pkg.dev/${PROJECT_ID}/agents/stackexchange-agent:latest"
gcloud run deploy stackexchange-agent --image ... --region us-central1 --allow-unauthenticated --port 8080
gcloud run services update stackexchange-agent --region us-central1 --set-env-vars "PUBLIC_URL=<service url>"
```

`PUBLIC_URL` makes the agent card advertise the real Cloud Run address. Card:
`https://stackexchange-agent-nt4fmmqf2a-uc.a.run.app/.well-known/agent-card.json`.

### Task 4 - Bug DB agent on GKE (generated with the Antigravity CLI)

**Goal:** build and deploy an agent that queries a BigQuery bug database, running on GKE Autopilot with a public A2A endpoint.

1. `agents-cli setup --agent all` and Terraform were installed.
2. The Antigravity CLI (`agy`, run with `--dangerously-skip-permissions` in Cloud Shell) was given the lab's Bug DB prompt. It scaffolded `bq-agent` (ADK agent with BigQuery tools), the infrastructure through `agents-cli infra single-project --apply`, and the GKE deployment.
3. `agents-cli deploy` created the GKE Autopilot cluster `bq-agent` (`us-central1`), the `bq-agent` namespace and Kubernetes service account, and a Google service account `bq-agent-app@${PROJECT_ID}.iam.gserviceaccount.com` bound with **Workload Identity** (`roles/iam.workloadIdentityUser` on `[bq-agent/bq-agent]`).
4. BigQuery access for that service account:

```bash
for r in roles/bigquery.jobUser roles/bigquery.dataViewer; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:bq-agent-app@${PROJECT_ID}.iam.gserviceaccount.com" --role="$r"
done
```

5. The Service came up as an **internal** load balancer (`10.0.0.3`), which the root agent could not reach. Fix: remove the `cloud.google.com/load-balancer-type: Internal` annotation and re-create it as a public `LoadBalancer`; it received `EXTERNAL-IP 34.61.160.133`. The deployment's `APP_URL` was pointed at the public address so the agent card advertises it:

```bash
kubectl annotate svc bq-agent -n bq-agent cloud.google.com/load-balancer-type-
kubectl set env deployment/bq-agent APP_URL=http://34.61.160.133:8080 -n bq-agent
```

Card: `http://34.61.160.133:8080/a2a/app/.well-known/agent-card.json`
Test: `agents-cli run --url http://34.61.160.133:8080 --mode a2a "Have we seen a memory leak in a background worker before?"`

### Task 5 - The root Code Assist agent (callbacks, auth, workflow, skill)

**Goal:** wire the five specialists into one ADK 2.0 `Workflow` and publish the skill the manual-search agent uses.

**`app/callbacks.py`** - save each specialist's answer into session state so the synthesizer can read it:

```python
def capture_response_to_state(state_key):
    async def _after_agent_callback(callback_context):
        for event in reversed(callback_context.session.events):
            if event.author == callback_context.agent_name and event.content and event.content.parts:
                text = "".join(p.text for p in event.content.parts
                               if getattr(p, "text", None) and not getattr(p, "thought", False))
                if text:
                    callback_context.state[state_key] = text
                    break
        return None
    return _after_agent_callback
```

**`app/auth.py`** - `GoogleADCAuth._apply` must refresh and attach the Application Default Credentials token to every outgoing request:

```python
from google.auth.transport.requests import Request as _GoogleAuthRequest
self._creds.before_request(_GoogleAuthRequest(), request.method, str(request.url), request.headers)
```

**`app/agent.py`** - the remote specialists and the workflow graph:

```python
github_agent = RemoteA2aAgent(
    name="github_agent",
    description="Searches GitHub repositories, issues and pull requests for context related to the error.",
    agent_card=GITHUB_AGENT_URL,
    httpx_client=google_authed_client(),      # ADC-authenticated client for Agent Runtime
    use_legacy=False,                         # new A2A extension
    after_agent_callback=capture_response_to_state("github_findings"),
)
stackexchange_agent = CleanQueryRemoteA2aAgent(
    name="stackexchange_agent",
    description="Searches Stack Exchange for community answers and accepted fixes for the error.",
    agent_card=STACKEXCHANGE_AGENT_URL,
    after_agent_callback=capture_response_to_state("stackexchange_findings"),
)

root_agent = Workflow(
    name="code_assist_agent",
    edges=[
        ("START", query_extractor),
        (query_extractor,
         (manual_search_agent, github_agent, stackexchange_agent, salesforce_agent, bug_db_agent),
         merge),                               # merge is a JoinNode: waits for all five
        (merge, synthesizer),
    ],
)
```

**Root `.env`** (after Tasks 2-4): `GITHUB_AGENT_URL`, `STACKEXCHANGE_AGENT_URL`, `BQ_AGENT_URL`, `DATASTORE_ID=code-manuals-datastore`, `DEVELOPER_KNOWLEDGE_MCP_URL=https://developerknowledge.googleapis.com/mcp`, `SKILL_REGISTRY_LOCATION=us-central1`, `MODEL=gemini-3.5-flash` (`SALESFORCE_AGENT_URL` is filled in Task 7).

**Skill Registry** - the `using-developer-knowledge-mcp` skill was published so the manual-search agent can load instructions for the Developer Knowledge MCP server at run time:

```bash
uv run python scripts/publish_skill.py --project "$PROJECT_ID" --location us-central1
agents-cli install
```

### Task 6 - Deploy the root agent and publish it to Gemini Enterprise

**Goal:** run the root agent on Agent Runtime and make it available to users in Gemini Enterprise.

```bash
rm -rf .venv
agents-cli deploy --project "$PROJECT_ID" --no-confirm-project --no-wait --update-env-vars "$(...from .env...)"
agents-cli deploy --status
gcloud beta services identity create --service=aiplatform.googleapis.com --project="$PROJECT_ID"
for r in roles/aiplatform.user roles/discoveryengine.viewer; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:service-434200644331@gcp-sa-aiplatform-re.iam.gserviceaccount.com" --role="$r"
done
```

Console steps: tested the deployment in the Agent Platform playground; created the Gemini Enterprise app `enterprise-app` (location `global`) and set **Authentication -> Google Identity**. Then published:

```bash
agents-cli publish gemini-enterprise \
  --gemini-enterprise-app-id "projects/434200644331/locations/global/collections/default_collection/engines/enterprise-app" \
  --display-name "Code Assist" \
  --description "Researches a production error across a bug database, the engineering handbook, Salesforce, GitHub, and Stack Exchange, and returns one cited fix."
```

Finally the **Code Assist** agent was granted the *Agent User* permission and opened from the Gemini Enterprise web app.

### Task 7 - Salesforce agent on Cloud Run

**Goal:** add a CRM specialist that authenticates to Salesforce with a server-to-server OAuth flow and plugs into the root agent.

Code the lab left as TODOs:

```python
# app/salesforce_client.py - authenticate(): 2-legged client-credentials grant
resp = requests.post(
    f"https://{self.domain}/services/oauth2/token",
    data={"grant_type": "client_credentials",
          "client_id": self.client_id,
          "client_secret": self.client_secret},
    timeout=_TIMEOUT_SECONDS,
)

# app/app_utils/a2a.py - convert the incoming A2A request into an ADK run request
run_request = convert_a2a_request_to_agent_run_request(request, part_converter)

# app/agent.py - long-term memory
async def generate_memories_callback(callback_context):
    await callback_context.add_session_to_memory()   # write memories every turn

root_agent = Agent(
    name="salesforce_agent",
    after_agent_callback=generate_memories_callback,
    tools=[search_salesforce, PreloadMemoryTool()],  # PreloadMemoryTool reads prior memories
    ...
)
```

Deploy (the Salesforce client id / secret / domain go in `.env`, never in git):

```bash
uv lock                                   # pre-flight failed: uv.lock was out of sync with pyproject.toml
agents-cli deploy --project "$PROJECT_ID" --region us-central1 --no-confirm-project --update-env-vars "$(...from .env...)"
gcloud run services add-iam-policy-binding salesforce-agent --region us-central1 \
  --member=allUsers --role=roles/run.invoker
agents-cli run --url "$SF_URL" --mode a2a "ADR-007"
```

The Salesforce card URL was written into the root `.env` as `SALESFORCE_AGENT_URL` and the root agent was redeployed, so it now blends Salesforce results (for example, asking the root agent about `ADR-007`).

### Task 8 - Memory Bank: remember users across sessions

**Goal:** give the Salesforce agent persistent, per-user memory and make the root agent forward the user's identity.

1. **Identity forwarding** - `code-assistant/app/app_utils/a2a.py` returns the calling user in the A2A request metadata so each memory is scoped to the right user:

```python
return {"user_id": ctx.user_id}
```

2. **Memory Bank creation** - `salesforce-agent/scripts/create_memory_bank.py` `main()` is idempotent: it lists reasoning engines, prints `found <name>` if one with the display name already exists, otherwise creates one (long-running operation) and prints `creating <name>`, then `MEMORY_BANK_ID=<id>`.

```bash
GOOGLE_CLOUD_PROJECT="$PROJECT_ID" MEMORY_BANK_LOCATION=us-central1 uv run python scripts/create_memory_bank.py
```

3. `MEMORY_BANK_ID` and `MEMORY_BANK_LOCATION=us-central1` were appended to `salesforce-agent/.env`, the Salesforce agent was redeployed with them, and public invoker access was re-applied. The root agent was redeployed with the identity fix.

**Manual verification (Gemini Enterprise web app):**
1. Say: *"I'm on the Payments team and I only care about Spanner documents."*
2. Wait about a minute and start a **new** conversation.
3. Ask a related question - the agent recalls the Payments team / Spanner preference from Memory Bank.

---

## 4. Problems hit and how they were fixed

| Problem | Cause | Fix |
|---|---|---|
| Root agent deployed with an empty graph, so no specialist was ever called | `Workflow(... edges=[] ...)` was still the empty TODO | Filled in `START -> query_extractor -> fan-out -> merge -> synthesizer` and redeployed |
| Bug DB unreachable from the root agent | GKE Service was created with an internal load balancer (`10.0.0.3`) | Removed the `load-balancer-type: Internal` annotation, re-created as external, used `EXTERNAL-IP` in `BQ_AGENT_URL` and `APP_URL` |
| Bug DB `kubectl` / `gcloud` errors | Literal `<PLACEHOLDER>` text pasted into commands | Replaced with the real project / cluster / namespace values |
| Skill Registry returned an empty response | Skill not published yet | Ran `scripts/publish_skill.py` for `using-developer-knowledge-mcp` |
| `RemoteA2aAgent` calls to Agent Runtime need an ADC token on every request | `GoogleADCAuth._apply` did not attach a refreshed token | Called `creds.before_request(Request(), method, url, headers)` |
| Salesforce deploy blocked: `Pre-flight [lockfile-stale]` | `uv.lock` out of sync with `pyproject.toml` (`google-adk` changed) | `uv lock`, then redeploy |
| Memory test would not recall | `PreloadMemoryTool()` missing from the Salesforce agent's `tools` | Added it next to `search_salesforce` |
| Cloud Shell would not open another terminal | Editor limit of 6 terminal sessions | Reused idle tabs |

---

## 5. Key concepts

- **A2A (Agent2Agent):** open protocol for agents to discover each other through an *agent card* and exchange tasks over JSON-RPC, regardless of framework or hosting.
- **ADK 2.0 `Workflow`:** graph of nodes and edges; tuples fan out to parallel nodes and a `JoinNode` waits for all branches before continuing.
- **Agent Runtime (Vertex AI reasoning engines):** managed hosting for ADK agents, with an A2A endpoint and IAM-based access.
- **MCP:** Model Context Protocol; used here for GitHub tools and the Developer Knowledge server.
- **Skill Registry:** central store of reusable skills that agents load at run time.
- **Workload Identity (GKE):** maps a Kubernetes service account to a Google service account so pods call BigQuery without keys.
- **Memory Bank:** managed long-term memory for agents; memories are written after each turn and preloaded before the next, scoped by `user_id`.
- **Gemini Enterprise:** the end-user surface where the published agent is used with Google Identity sign-in.

## 6. Security notes

- Salesforce client id/secret, the GitHub PAT and every `.env` stay out of git.
- Identity for service-to-service calls comes from ADC and Workload Identity, not stored keys.
- `stackexchange-agent` and `salesforce-agent` were opened with `allUsers` `run.invoker` only because the lab requires it; do not do that for real data.
- All resources live in a temporary lab project and are deleted when the lab ends.
