# MoiraWeave CLI

Create a workspace, start the platform and send your first message from
the terminal. The dashboard shares the same run history, so a teammate
can inspect a failed job without reproducing it.

[Command walkthrough](https://moiraweave-labs.github.io/moiraweave-docs/quickstart/) · [Connect a local model](https://moiraweave-labs.github.io/moiraweave-docs/model-agent/)

![Run history for the demo agent and a local Ollama assistant](assets/runs.png)

## Try the demo agent

Use Git, uv and Docker with Compose. The first command replaces an existing
uv tool installation of the CLI. Setup chooses free local ports. The demo
works without a model or provider credentials.

```bash
uv tool install --force --python 3.13 git+https://github.com/moiraweave-labs/moiraweave-cli.git@87c94efab41c2c1990f5616dd61399937ee15e1d
moira setup my-moiraweave-workspace --defaults
cd my-moiraweave-workspace
docker compose pull api-gateway worker ui
moira up
moira agent chat demo-agent "hello" --watch
```

Open the URL printed by setup (usually [Agents](http://localhost:3000/agents)).
Sign in with `admin` / `demo-password` for local testing. The demo echoes the
message. Choose **Inspect** to see events and the `demo-reply.json` artifact.

For generated replies, [create a model agent](https://moiraweave-labs.github.io/moiraweave-docs/model-agent/).
You can [schedule a follow-up](https://moiraweave-labs.github.io/moiraweave-docs/schedules/)
and check for incidents with `moira schedule check --json`.

Run `moira doctor` to diagnose startup issues. Use `moira down` to stop the
workspace and retain its data. Restart with `moira up`.

## Guided setup from this checkout

For the new setup wizard, install the current checkout from the CLI
repository. Choose a new directory outside the repository.

```bash
uv tool install --force --python 3.13 .
moira setup ../my-agent-workspace
cd ../my-agent-workspace
moira up
```

Choose the echo demo or provide the base URL of a running agent that
implements MoiraWeave's generic HTTP adapter. The URL must be reachable
from the worker container. A raw model API needs an adapter.

Setup suggests free ports, shows the plan and waits for confirmation.
It writes a private workspace without starting services. Use
`moira setup ../my-agent-workspace --defaults` for unattended setup.
Add `--agent-endpoint https://agent.example.org` to select an external agent.
Set port variables in the shell to require specific ports. Within a workspace
the CLI reads the gateway port from `.env` unless overridden by the shell
or `--api-url`.

## Search documents across languages

With the CLI installed from this checkout, opt in when creating a workspace.

```bash
moira setup ../multilingual --defaults --semantic
cd ../multilingual
moira up
```

Setup writes configuration only. On first startup, a temporary container
uses the configured gateway image to download and test multilingual MiniLM
(about 240 MiB). Only the model cache is mounted during this step. Subsequent
starts mount the cache read-only and use the encoder offline. Workspaces
without this option keep keyword matching by default.

For an existing workspace, set the following value in `.env` and run
`moira up` to regenerate the Compose override.

```dotenv
EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
```

Sign in as an administrator and attach documents to your own Ollama or
OpenAI-compatible agent session with MCP disabled. The echo demo does
not answer questions about files. Check for **Semantic search** in the
document dialog. Excerpts still go to the chat provider you configured.

To return to keyword search, clear `EMBEDDING_MODEL` and run `moira up`.
Replace previously attached files after changing modes to reindex them.
Backups exclude `.moiraweave/models/`. After restoring a backup, copy this
directory from the original trusted workspace for offline use, or allow the
first startup to download the encoder again.

## Run two local workspaces

With this checkout, setup writes a unique Compose project name at the top
of each new `docker-compose.yml`. Two independent workspaces can use the
same directory name, such as `client-a/demo` and `client-b/demo`. They
get separate networks and volumes. Start the first stack before setting
up the second so setup can select free ports.

Keep the generated name when moving a workspace. To create a separate copy,
use backup and restore. Copying the directory also copies its project name.
A shell or `.env` override of `COMPOSE_PROJECT_NAME` takes precedence. Sharing
an override can direct both workspaces to the same containers and data.

Older workspaces keep their original network. To migrate a generated workspace,
run `moira down`, remove only the nested `name: moiraweave-net` line under
`networks` in `docker-compose.yml`, then use this CLI to run `moira up`.
Reconnect any separately managed model containers to the new network.
Custom workload network names remain explicit.

## Manage a workspace

- `moira down` removes the Compose project's containers, including orphaned
  workloads. It keeps named volumes and workspace files. Use a distinct
  Compose project name per workspace. Stop external model servers separately.
- `moira restart` recreates containers using the last generated workload
  configuration. Use `moira up` after editing manifests to regenerate it.
- `moira upgrade` pulls the configured gateway, worker and UI images for
  a running stack. It leaves databases, workloads and the CLI alone.
  Back up first and finish active runs. A failed pull prevents recreation.
  Pinned tags stay pinned.
- Use `moira upgrade --no-pull` for local builds or offline installations.
  Set the three image references in the workspace `.env` first. The CLI
  checks that Docker has each image before stopping any service. It skips
  registry pulls and builds.

Both upgrade modes briefly stop the gateway, worker and UI before starting
the configured versions together. This keeps old processes away from a
database migration. If startup fails, inspect `docker compose logs api-gateway
worker` before retrying. An older image may require restoring the matching
database backup.

Set `API_GATEWAY_PORT` and `MOIRAWEAVE_UI_PORT` in the workspace
`.env` to change ports. An explicit `--api-url` overrides the gateway
readiness URL.

## Back up and recover a local workspace

Use the CLI from this checkout. Finish active runs, stop external writers
and run these commands from a standard local workspace. Use a new directory
outside the workspace for each snapshot.

```bash
moira down
moira backup ../my-snapshot
moira restore ../my-snapshot --verify-only
```

The snapshot contains PostgreSQL, Redis and Qdrant data, `.env`,
`moiraweave.yaml`, `docker-compose.yml`, workloads and artifacts. It excludes
CLI login tokens, generated deployments, external models and files outside
these paths. Temporary containers use the stock Redis Alpine image to copy
the volumes offline. The original workspace stays stopped until `moira up`.

**Keep snapshots private.** They include secrets and conversations and are
not encrypted. Encrypt them before transfer or off-site storage. SHA-256
checks detect corruption. Only restore trusted snapshots.

Restore to a new directory. The CLI replaces its generated project name
before creating volumes. For legacy or customized Compose files, choose a
distinct project name yourself. If you exported
`COMPOSE_PROJECT_NAME`, unset it first. Use the same architecture and
compatible database versions. Restore checks all hashes before writing and
refuses existing directories or volumes.

```bash
moira restore ../my-snapshot ../recovered-workspace
cd ../recovered-workspace
# Review .env, image versions and port assignments before starting.
moira up
moira run list --limit 5
```

A restore keeps the original port assignments. Change them in the restored
`.env` before running both stacks together. Keep older stacks with a shared
network offline while testing their restored copies. Shell overrides, custom
mounts, symlinks and external services
are outside the snapshot scope.

## Monitor scheduled messages

Use an administrator login for your own sessions. The CLI uses the workspace
login or a login token supplied through `MOIRA_TOKEN`. API keys cannot read
personal schedules. The gateway must support `/v1/schedules/attention`.

```bash
moira schedule check --json
moira schedule list --attention
moira schedule list --agent docs --limit 10 --offset 0 --json
moira schedule pause docs "$SESSION_ID"
moira schedule resume docs "$SESSION_ID" --at 2030-01-03T09:00:00+01:00
```

Set `SESSION_ID` to the ID from the list. To resume, choose a future time
with an explicit UTC offset or Z. The gateway must support `/schedule/resume`.
Only paused schedules can resume. The original message and repeat interval
stay unchanged, and missed deliveries are skipped.

Run `moira schedule check --json` from an existing monitor even when the
browser is closed. Each invocation checks once. The gateway must be running.

| Exit code | Meaning | Output |
| --- | --- | --- |
| 0 | All schedules healthy | `{"count": 0}` |
| 3 | One or more schedules need attention | A count across all pages |
| 1 | Check failed, for example due to an expired login | Diagnostic text |

Check the exit code before parsing JSON. Treat any unexpected code as a
monitoring error. The CLI installs no background service.

The list shows the affected agent, session ID and reason without printing
scheduled messages. Inspect the last run before retrying a delivery. Pausing
an active schedule stops future deliveries. A message already claimed can
still run, and a previous failed run may still appear in the incident list.

## Diagnostics

Use `moira doctor` whenever the local stack does not start cleanly:

```bash
moira doctor
moira doctor --json
moira workload preflight demo-agent
```

Doctor prints both the raw checks and a deployment readiness guide. For real
agents such as Hermes or OpenClaw, the guide turns missing secrets, Docker
issues, generated Compose gaps, API/UI reachability, and deployment record gaps
into concrete next commands. The `--json` output includes the same
`action_guide` data for automation. Use `moira workload preflight <name>` after
a workload exists in the API to run the control-plane checks for that specific
runtime, target, and environment.

For development or private registries, override platform images in `.env`:
`MOIRAWEAVE_API_GATEWAY_IMAGE`, `MOIRAWEAVE_WORKER_IMAGE`, and
`MOIRAWEAVE_UI_IMAGE`.

Official platform images are built and pushed by GitHub Actions. For a clean
first run without `docker login ghcr.io`, the GHCR packages must also be public:
`moiraweave/api-gateway`, `moiraweave/worker`, and `moiraweave-ui`.
Transient registry timeouts, 429s, or temporary GHCR issues are reported as
warnings by `moira doctor`; private, missing, or denied images remain blocking
errors.

The CLI also publishes `ghcr.io/moiraweave-labs/moiraweave-cli:latest`. That
image includes `moira`, Helm, and `kubectl` so it can run the Kubernetes
deployment controller inside a cluster, CI runner, or operator shell.
The Docker workflow keeps Trivy strict for the image and temporarily excludes
only `/usr/local/bin/kubectl` while the latest stable upstream kubectl embeds a
vulnerable `golang.org/x/net`; remove that exclusion as soon as Kubernetes
publishes a rebuilt stable binary.

Start from another agent template when you want the first run to be a real
runtime instead of the demo:

```bash
moira up --agent hermes
moira up --agent openclaw
moira up --agent external-agent --agent-endpoint https://agent.example.com
```

Hermes/OpenClaw templates validate required secrets before Docker starts. Add
them to `.env` or export them in the shell. Use `moira up --agent demo-agent`
for a no-secret first run. Their web search, browser, terminal, MCP, memory,
and native channel tools stay inside the agent runtime; MoiraWeave only prepares
the declared deployment boundary and observes health, runs, events, and
artifacts through the adapter.

For Kubernetes, keep values in Kubernetes Secrets or an external secret
manager. The CLI can verify key names without printing values:

```bash
moira secrets list --target kubernetes --env dev --kubernetes-secret moiraweave-secrets
```

## Command Surface

- `moira init`: create a MoiraWeave workspace.
- `moira up --agent demo-agent|hermes|openclaw|generic-http-agent|external-agent`: initialize if needed, start the local stack, and register workloads.
- `moira doctor`: diagnose local onboarding blockers before Docker starts.
- `moira demo agent`: create a no-secret mock agent workload.
- `moira workload new|list|show|deploy|status|preflight|logs`: manage workload manifests.
- `moira run submit|list|watch|cancel|events|artifacts`: operate workload runs.
  Use `moira run list --env prod` and `moira run artifacts <run-id> --env prod`
  when you need the same environment-focused view as the UI.
- `moira run dead-letter list|replay|purge`: inspect, recover, or clean failed dispatch messages.
- `moira agent chat`: create a session if needed and send one message.
- `moira agent session create|message|history`: interact with agent sessions.
- `moira agent channel-message`: simulate Telegram, Slack, Discord, or webhook ingress. The channel must be listed in the agent workload's `spec.agent.exposedChannels`.
- `moira deploy local|k8s`: generate Compose or Helm values from workload manifests.
- `moira deploy controller run`: claim queued Kubernetes deployment operations and execute Helm/kubectl outside the UI.
- `moira env list`: inspect environment-scoped deployment and operation counts.
- `moira ops alerts`: inspect actionable retry, lost-run, dead-letter, and deployment-operation alerts.
- `moira secrets list`: inspect required secret names from local `.env`, shell environment, or Kubernetes Secret keys.
- `moira security me`: show the current subject, role, credential type, and team scope.
- `moira security bootstrap-admin`: create the first persistent admin when demo auth is disabled.
- `moira security user list|create|update|enable|disable|password-change|password-reset`: manage persistent users.
- `moira security team list|create|update|members|add-member|remove-member`: manage teams and memberships.
- `moira security api-key list|create|rotate|revoke`: manage hashed API keys; create and rotate print one-time secrets.

Use `--channel` for channels MoiraWeave owns through its API gateway. Use
`--external-channel telegram` when the agent runtime owns Telegram directly and
MoiraWeave should only supervise the workload.

Identity commands talk to the API gateway and use `MOIRA_TOKEN` or the
workspace token saved by `moira up`. API keys can optionally be scoped with
`--team-id` so automation runs as a team-aware operator instead of a global
admin.

## Workspace Model

```text
your-workspace/
  moiraweave.yaml
  .env
  .moiraweave/
    workloads/
    artifacts/
    deploy/
```

Workloads are ordinary YAML manifests. MoiraWeave deploys and observes the
runtime, but model and agent internals stay inside the workload image.

## Development

```bash
uv sync --frozen
uv run ruff check moira_cli tests
uv run mypy moira_cli
uv run pytest
```

## Related Repositories

- [moiraweave](https://github.com/moiraweave-labs/moiraweave): runtime services and infrastructure
- [moiraweave-ui](https://github.com/moiraweave-labs/moiraweave-ui): integrated Ops dashboard
- [moiraweave-docs](https://github.com/moiraweave-labs/moiraweave-docs): documentation site
