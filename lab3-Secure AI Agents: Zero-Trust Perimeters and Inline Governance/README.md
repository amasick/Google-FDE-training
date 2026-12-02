# Lab 3: Secure AI Agents: Zero-Trust Perimeters and Inline Governance

Lab ID L400-APEX-004 (Google Labs for Sales, FDE track).

## Goal
Take an ADK agent and its MCP tool from "it works" to "it is governed". Three independent layers wrap the agent:
network (all egress through a gateway), identity (only the agent's own principal may reach a given tool), and content (prompts and responses inspected inline).

## Architecture

~~~
User
  |
Agent Runtime (ADK agent "hello-world-agent", AGENT_IDENTITY)
  |  agentGatewayConfig.agentToAnywhereConfig -> gateway-egress
  v
Agent Gateway "gateway-egress"  (internal ALB, Private Service Connect network attachment)
  |-- IAP authz extension   : is this agent principal an iap.egressor on the target registry resource?
  |-- Model Armor extension : request/response templates + SDP (DLP) inspect/de-identify templates
  v
Tool service (Cloud Run MCP server), registered in Agent Registry
~~~

| Piece | Role |
|---|---|
| Agent Gateway + PSC network attachment | Single controlled egress path for the agent |
| Agent Runtime (Reasoning Engine) | Hosts the ADK agent; identity is a workload-identity principal, not a service account key |
| Agent Registry | Catalog of tools/agents; the agent discovers the tool URL from the registry entry |
| IAP egress authorization | `roles/iap.egressor` on the registry McpServer resource, per agent principal |
| Model Armor | Prompt-injection / RAI / malicious-URI filters on request and response |
| Sensitive Data Protection (DLP) | Inspect + de-identify templates (SSN, card, phone, email) used by Model Armor |
| Terraform | Network, gateway, authz extensions/policies, Model Armor, with policy switches `enable_iap_enforcement` and `enable_model_armor` |

## What each stage does (master.sh)

| Stage | Action | Lab checkpoint |
|---|---|---|
| T1 | Copy lab files, create Vertex service agent, install agents-cli, install real Terraform, init | |
| T2 | `terraform apply` base infra with IAP and Model Armor both off | AT1 Deploy base infra |
| T3a-b | Deploy tool to Cloud Run, register it in Agent Registry (REST) | |
| T3c-e | `agents-cli deploy --agent-identity`, PATCH gateway onto the runtime, grant roles, register agent | AT2 Deploy runtimes |
| T4 | Invoker + token-creator bindings, `roles/iap.egressor` on the registry resource, Terraform flips IAP from dry-run to enforced | AT3 Enforce access control |
| T5 | Ask "what is the capital of France?" through the gateway, expect Paris | AT4 Verify ingress invocation |
| T6 | Terraform: Model Armor templates, SDP templates, floor setting, authz extension + policy on the gateway | AT5 Content safety policies |
| T7 | Prompt-injection test (blocked) and SSN test (redacted) | AT6 Test safety triggers |
| T8 | `scripts/lab-cleanup.sh` (only after all checks are scored) | |

## What we learned

### Concepts
- Zero trust for agents is layered: the gateway controls where traffic can go, IAP decides who may go there, Model Armor decides what may be said.
- Agent identity is a principal of the form `principal://agents.global.org-<ORG>.system.id.goog/resources/aiplatform/projects/<NUM>/locations/<REGION>/reasoningEngines/<ID>`. Every IAM binding for the agent (run.invoker, iap.egressor, token creator, roles/browser) targets that principal.
- Policy is code: the same Terraform has switches for enforcement. The plan for T4 showed the IAP authz extension losing `iamEnforcementMode = DRY_RUN`, which is the whole difference between observing and enforcing.
- The agent does not hard-code the tool URL. It reads `interfaces[0].url` from the registry entry, so the registered URL must be exactly what the tool serves.
- Content safety is inline: a prompt-injection request returned HTTP 403 with the custom Model Armor message, and the SSN came back as `[US_SOCIAL_SECURITY_NUMBER]`.

### Gotchas (symptom -> cause -> fix)
1. **Terraform "worked" but nothing changed.** Cloud Shell ships a `terraform` stub that prints install text and exits 0. Check with `terraform version | grep ^Terraform`, not exit codes.
2. **Terraform vanished mid-lab.** Cloud Shell sessions are ephemeral; only `$HOME` persists. Install the binary and also copy it to `~/.local/bin`.
3. **Task 5 passed even though enforcement was never applied.** A passing functional test does not prove the policy is on. Confirm the Terraform apply output (`1 changed`, `DRY_RUN -> null`).
4. **Tool call 404.** The registered URL ended in `/mcp`, but the lab's tool server only answers POST on `/`. The registry URL cannot be patched cleanly; delete and recreate the service entry with the right URL.
5. **Tool name mismatch.** The server exposes `get_santized_record` (typo included). The registry entry should match the server.
6. **IAP `set-iam-policy` rejected the file.** The gcloud command wants a bare policy (`{"bindings": [...]}`), not the REST wrapper `{"policy": {...}}`.
7. **Patching a script twice broke it.** A non-idempotent `sed` appended `| jq .policy` twice and wrote `null`. Guard patches with a `grep -q` first.
8. **Gateway patch looks stuck.** The runtime update takes a few minutes to appear in the deployment spec; poll instead of assuming failure.
9. **SSN not redacted.** The DLP detector validates structure; an arbitrary SSN-looking value was returned unchanged. Use the lab's exact test value.
10. **Cleanup order matters.** `lab-cleanup.sh` deletes what the "Check my progress" buttons inspect, so score all six checks first.
11. **Big pastes into Cloud Shell can corrupt.** A long heredoc pasted into the terminal got garbled; check what was written (line count, last line) before committing.

### Debugging method that worked
Verify one layer at a time: tool directly, then registry entry, then IAM bindings, then gateway attachment, then policies. Read what each layer actually returned instead of trusting a success exit code.

## Reproduce
~~~bash
export SSN_TEST='<value from the lab page>'
bash master.sh 2>&1 | tee -a master.log
~~~
Progress markers live in `~/.master_state`. Delete a marker (for example `t4`) to rerun that stage.

## Notes
- The SSN default in `master.sh` is a placeholder; the real value comes from the lab page.
- Terraform state is not committed.
