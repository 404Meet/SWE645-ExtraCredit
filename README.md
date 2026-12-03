# SWE 645 Extra Credit — Agentic AI Student Survey

This project extends the actual Assignment 3 ZIP with a React chat page, six FastMCP tools, a separate LangGraph service, a Docker Compose development environment, and an updated three-service Helm chart. Existing REST routes, database schema and survey pages are preserved. The code is a deployment-ready implementation draft, not proof of a live deployment. See `docs/VERIFICATION.md` for checks performed and outstanding checks.

## 1. Architecture and file map

```text
Browser / React (port 8080 locally)
  ├─ /api/surveys → Nginx → survey-backend:8000 → SQLModel → MySQL/RDS
  └─ /agent/query → Nginx → survey-agent:8001 → LLM (intent/fields)
                                      └─ MCP HTTP → survey-backend:8000/mcp/
                                                       └─ shared CRUD → database
```

```text
backend/
  app/database.py          Original engine + local SQLite compatibility
  app/models.py            Original Survey, SurveyCreate, SurveyUpdate, SurveyRead
  app/routes/surveys.py    Original REST CRUD (also reused by MCP)
  app/mcp_tools.py         Six typed MCP tools, search, stale-record checks
  app/main.py              FastAPI startup + MCP mount/lifespan
  tests/mcp_smoke.py       Live six-tool integration smoke test
  requirements.txt         Runtime dependencies
  dockerfile               Original container recipe
agent/
  app/schema.py            LLM output schema, survey validation
  app/llm.py               OpenAI-compatible LLM request/JSON extraction
  app/mcp_client.py        FastMCP client using actual Streamable HTTP
  app/graph.py             Five LangGraph nodes, routing and session state
  app/main.py              POST /agent/query and session locking
  tests/test_graph.py      Mock LLM/MCP workflow tests
  requirements.txt
  dockerfile
frontend/
  src/pages/AISurveyAssistant.jsx  Chat, guidance, sample prompts, confirmation
  src/services/agentApi.js         Agent API fetch
  src/App.jsx                      /assistant route
  src/components/Navbar.jsx        Assistant navigation link
  src/styles.css                   Chat styles appended to existing theme
  vite.config.js                   Local dev API proxies
  nginx.conf                       Production /api and /agent proxies
  dockerfile                       Existing React/Nginx multistage image
helm/student-survey/
  Chart.yaml, values.yaml
  templates/                       Original backend/frontend + new agent manifests
compose.yaml                       All three services; local SQLite volume
.env.example                       Configuration example (no credentials)
Jenkinsfile                        Optional build/push pipeline for all three images
scripts/demo.py                    Live end-to-end demo (disposable database only)
docs/                              Design document, diagrams, demo and verification
```

## 2. Prerequisites

Install Python 3.12, Node.js 22, Docker Desktop (with Compose and Buildx), Helm 3, kubectl, AWS CLI, and have an existing EKS/RDS deployment from Assignment 3. A usable OpenAI-compatible API key and exact model ID are required. Use a new unique image tag per deployment. All commands are from the project root on macOS/Linux unless stated otherwise.

Unzip and enter the project:

```bash
unzip SWE645-ExtraCredit.zip
cd SWE645-ExtraCredit
```

## 3. Understand and run the MCP backend first

The original REST CRUD functions take a SQLModel `Session`; the MCP wrapper creates its own session and calls those same functions. The server exposes typed arguments and returns dictionaries (structured JSON). Update/delete receive the exact snapshot presented to the user; the backend locks the row on MySQL and rejects stale snapshots. The original REST update remains a full PUT, while the MCP wrapper merges the requested fields with the current row.

For a safe local run, use SQLite rather than writing to RDS. Open Terminal 1:

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export DATABASE_URL=sqlite:///./survey-local.db
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://localhost:8000/docs` to verify the REST endpoints, or run:

```bash
curl http://localhost:8000/health
curl http://localhost:8000/api/surveys
```

### MCP Inspector (assignment requirement)

From a separate terminal:

```bash
npx -y @modelcontextprotocol/inspector
```

In the Inspector browser window, choose **Streamable HTTP**, enter `http://127.0.0.1:8000/mcp/`, Connect, then Tools > List Tools. All six tools must be present. Run `list_surveys` with `{}`. Run `search_surveys` with `{"filters":{"liked_most":["Dorm Rooms"]}}`. Run the live smoke test below for the other tools, and also capture Inspector screenshots. The tool endpoint is local/internal, not publicly exposed by Nginx.

```bash
# Terminal 2, from project root. Use only the disposable SQLite server.
cd backend
source .venv/bin/activate
ALLOW_TEST_WRITES=yes python tests/mcp_smoke.py
```

The test creates a synthetic record, reads it by ID, searches by email, lists records, updates its recommendation and deletes the test record. Direct Inspector calls are trusted operator calls and do not have chat-level confirmation; do not expose MCP publicly.

## 4. Start the agent service

The LLM returns a validated Plan with intent, survey fields, search filters, optional survey ID, and count-only flag. The graph is intentionally explicit, rather than handing unrestricted database writes to the LLM. The LLM cannot choose confirmation status or execute arbitrary SQL. `InMemorySaver` retains workflow state by `thread_id` (the browser's session UUID).

Open Terminal 3 from the project root:

```bash
cd agent
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp ../.env.example .env
# Edit .env locally: set OPENAI_API_KEY and LLM_MODEL.
# Optionally set LLM_BASE_URL and LLM_API_KEY_HEADER for your gateway.
export MCP_URL=http://127.0.0.1:8000/mcp/
uvicorn app.main:app --host 127.0.0.1 --port 8001
```

`LLM_BASE_URL` is the API root that precedes `/chat/completions`, not the full chat endpoint. OpenAI default: blank. The code supports an optional additional header such as `api-key`; it also sends the standard OpenAI Authorization header. Use the model/deployment ID your provider actually accepts. For the university API gateway, use the exact base URL, working header and model from your successful chat-completion request; do not assume the `/models` listing works. No key is needed to run mocked tests.

Test the agent endpoint with a unique session ID:

```bash
curl -s http://localhost:8001/agent/query \
  -H 'Content-Type: application/json' \
  -d '{"session_id":"d839c34e-09b2-4eb3-a0f7-d74e615e350d","query":"Create a survey for Jane Smith. She liked dorms and sports."}'
```

Expected: a list of missing fields, `requires_confirmation: false`, and a workflow trace. Use the same session ID for later messages. A complete draft yields `requires_confirmation: true`; send `Yes` only when satisfied, or `No` to cancel. The state is lost if the agent restarts; that is acceptable for the required per-session demonstration.

## 5. Start React

Open Terminal 4 from the root:

```bash
cd frontend
npm ci
npm run dev
```

Open the Vite URL (usually `http://localhost:5173/assistant`). The existing survey forms/list still operate. The assistant route displays guidance, prompts, chat, confirmation buttons and an expandable execution trace. Vite proxies `/api` to backend port 8000 and `/agent` to port 8001.

## 6. Test the LangGraph workflow

```bash
cd agent
source .venv/bin/activate
pip install pytest
python -m pytest -q tests/test_graph.py
```

The test injects a deterministic fake classifier and tool caller into the real graph. It checks missing-field intake, separate sessions, refusal to write without explicit confirmation, read/count, cancel, update, ambiguous names, selecting a valid record, and deletion. Run the live demo in `scripts/demo.py` separately with a valid model and disposable database.

## 7. Run all three containers locally (alternative to Steps 3–5)

From the root:

```bash
cp .env.example .env
# Edit .env; leave DATABASE_URL on SQLite for local testing.
docker compose config --quiet
docker compose up --build -d
docker compose ps
docker compose logs -f survey-agent
```

Open `http://localhost:8080/assistant`. Run Inspector on `http://localhost:8000/mcp/` and the live demo:

```bash
ALLOW_TEST_WRITES=yes python3 scripts/demo.py
```

Stop containers with `docker compose down`. The local database volume persists. `docker compose down -v` deletes the local database volume; only do this if you intentionally want to erase the disposable data. Do not use your RDS URL for destructive tests.

## 8. Build and publish the three Docker images

Make sure Docker Desktop is running. The existing Docker Hub namespace in the original chart is `404meet`; change it if needed. For an x86 EKS node group, build `linux/amd64`. Inspect your actual node architecture before choosing a platform:

```bash
kubectl get nodes -L kubernetes.io/arch
export DOCKERHUB_USER=404meet
export TAG=extra-v1
export PLATFORM=linux/amd64
# Use linux/arm64 instead for ARM nodes, or linux/amd64,linux/arm64 for both.
docker login
for service in backend agent frontend; do
  docker buildx build --platform "$PLATFORM" \
    -f "$service/dockerfile" \
    -t "$DOCKERHUB_USER/swe645-$service:$TAG" \
    --push "$service"
done
```

Do not use `latest` or reuse a tag if your cluster caches images. Private repositories require an image pull secret; this chart assumes your existing Docker Hub repositories are publicly pullable. The included Jenkinsfile is optional and builds/pushes these three images; it no longer automatically deploys the old two-service setup.

## 9. Deploy using your existing EKS cluster and RDS database

Use the existing Assignment 3 release `survey`, namespace `swe645-hw3`, and secret `survey-db`. The same MySQL table is used without migration. Back up your database and confirm you're pointing at the intended cluster and namespace. If you no longer have the cluster, recreate it and its RDS network access separately before proceeding.

```bash
# If kubeconfig needs refreshing, substitute the actual values:
# aws eks update-kubeconfig --region YOUR_REGION --name YOUR_CLUSTER
kubectl config current-context
kubectl get nodes
kubectl get namespace swe645-hw3
helm list -n swe645-hw3
kubectl get secret survey-db -n swe645-hw3
```

If the original namespace is absent, create it. If the original DB secret is absent, create it using the actual SQLAlchemy connection string, for example `mysql+pymysql://app_user:ENCODED_PASSWORD@RDS_ENDPOINT:3306/surveydb`. Use percent encoding for reserved password characters; use a limited-privilege app account rather than the RDS master user. RDS security groups should allow TCP 3306 only from the appropriate EKS node/pod security group, not the public internet. Do not run the following if a working secret already exists unless you intend to replace it:

```bash
# Only if needed:
kubectl create namespace swe645-hw3
# Set DATABASE_URL securely in your local shell; then:
printf 'DATABASE_URL=%s\n' "$DATABASE_URL" | kubectl -n swe645-hw3 create secret generic survey-db --from-env-file=/dev/stdin --dry-run=client -o yaml | kubectl apply -f -
```

Create the separate LLM key secret. Set `OPENAI_API_KEY` securely in your shell or read it from your configured local environment first; don't paste it into Helm values or source files.

```bash
printf 'OPENAI_API_KEY=%s\n' "$OPENAI_API_KEY" | kubectl -n swe645-hw3 create secret generic survey-llm --from-env-file=/dev/stdin --dry-run=client -o yaml | kubectl apply -f -
```

Set the non-secret deployment parameters (adjust to your actual provider):

```bash
export LLM_MODEL=gpt-4o-mini
export LLM_BASE_URL=''   # blank for OpenAI; full API root for compatible provider
export LLM_API_KEY_HEADER='' # e.g. api-key, only if needed
helm lint ./helm/student-survey
helm template survey ./helm/student-survey -n swe645-hw3 > /tmp/survey-extra-rendered.yaml
helm upgrade --install survey ./helm/student-survey \
  --namespace swe645-hw3 --create-namespace --reset-values \
  --set-string frontend.image.repository="$DOCKERHUB_USER/swe645-frontend" \
  --set-string backend.image.repository="$DOCKERHUB_USER/swe645-backend" \
  --set-string agent.image.repository="$DOCKERHUB_USER/swe645-agent" \
  --set-string frontend.image.tag="$TAG" \
  --set-string backend.image.tag="$TAG" \
  --set-string agent.image.tag="$TAG" \
  --set-string agent.model="$LLM_MODEL" \
  --set-string agent.baseURL="$LLM_BASE_URL" \
  --set-string agent.apiKeyHeader="$LLM_API_KEY_HEADER" \
  --wait --timeout 10m
```

The chart uses the original service names, frontend NodePort 30081, and original secret name `survey-db`. If your live deployment used custom ports, secret names or replicas, inspect those values locally and pass the corresponding overrides before the upgrade. Never expose unauthenticated survey records to the public; use port-forwarding for the demo. This chart does not install ingress/authentication or a public load balancer.

## 10. Verify the deployed project

```bash
kubectl -n swe645-hw3 get pods -o wide
kubectl -n swe645-hw3 get services
kubectl -n swe645-hw3 rollout status deploy/survey-backend
kubectl -n swe645-hw3 rollout status deploy/survey-agent
kubectl -n swe645-hw3 rollout status deploy/survey-frontend
kubectl -n swe645-hw3 logs deploy/survey-agent --tail=100
kubectl -n swe645-hw3 logs deploy/survey-backend --tail=100
kubectl -n swe645-hw3 port-forward svc/survey-frontend 8080:80
```

Open `http://localhost:8080/assistant`. Capture actual `kubectl get pods` output showing three Running/Ready pods. Demonstrate the four workflows using synthetic records you created specifically for the demo. Show the existing survey list after each write and expand Workflow activity to show selected tool names (not private LLM reasoning). Follow `docs/DEMO.md`.

To test the deployed MCP using Inspector without publishing the service, run another terminal:

```bash
kubectl -n swe645-hw3 port-forward svc/survey-backend 8000:8000
npx -y @modelcontextprotocol/inspector
```

Connect to the local `/mcp/` URL. Use read-only calls against the actual RDS unless you explicitly intend to modify a synthetic record.

## 11. Troubleshooting

| Symptom | What to check |
|---|---|
| MCP 404 / 307 | Exact `http://...:8000/mcp/` (trailing slash); mount/lifespan; Streamable HTTP |
| LLM 401 / 403 | Key, provider endpoint, optional header, deployment/model ID, and egress restrictions |
| Agent asks to restate | Invalid LLM JSON, invalid enum/email/date, or wrong provider configuration; inspect agent logs |
| `CrashLoopBackOff` backend | `kubectl logs`, RDS hostname/port, DB secret, RDS network/security groups |
| `ImagePullBackOff` | Image repository/tag, private registry credentials, image platform |
| Nginx 502 | Agent/backend readiness, service names/ports, matching namespace |
| Helm pending upgrade | `helm status survey -n swe645-hw3`, `helm history`; resolve the failed operation before retrying |
| Duplicate record | Reply with one displayed survey ID; then confirm the exact record |
| Agent restarted before approval | Start a new chat and search before attempting a write |
| Write timed out | Check the REST survey list first; do not blindly repeat it |

If necessary, after checking the revision history, `helm rollback survey <previous-revision> -n swe645-hw3 --wait` restores prior Kubernetes resources; it does NOT undo database writes. No proof screenshots or video are fabricated in this package.

## 12. Deliverables

- Source code: entire ZIP (excluding credentials, caches, node_modules and Git history).
- Architecture: `docs/ARCHITECTURE.md` and `docs/architecture.svg`.
- Short design document: `docs/DESIGN.md`.
- Test and recording checklist: `docs/DEMO.md`.
- Actual deployment screenshot and video: capture after running the verification steps above.

### Scope and limitations

This is a classroom demonstration. Session memory is in RAM, single replica/worker; no authentication, durable conversation storage, rate limiting, or user-level authorization is implemented. Use synthetic data, keep the frontend and MCP endpoints private, and do not send real student PII to a model without institutional approval. The LLM is used for intent/field extraction, not for unrestricted tool execution. Search supports exact case-insensitive text matching and AND filters; the LLM requests clarification for unsupported constraints. No raw SQL is generated by the LLM. Package dependencies were chosen to target FastMCP 2.x, LangGraph 0.6/1.x and Pydantic 2.x; installation and live compatibility require verification in your environment.

References: Dr. Vinod Dubey, SWE645 Extra Credit Assignment, pp. 1–11; FastMCP v2 HTTP deployment and FastAPI integration documentation; LangGraph checkpointer documentation.
