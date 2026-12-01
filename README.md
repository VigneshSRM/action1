# Action1 agent skills

Agentic skill modules for the **Action1 REST API (v3.0)**, built from the official
spec at <https://app.na-2.action1.com/apidocs/>.

Every module is driven by **one file**: [`config.json`](./config.json) — API
credentials, region, default organization, and guardrails. It reads the raw REST API
through two small clients (Python + Node) and exposes the work as agent-readable
`SKILL.md` files.

```
config.json ──┬── lib/action1_client.py ── scripts/action1.py ── skills/action1-*/SKILL.md
              └── lib/action1-client.mjs
```

## Quickstart

```bash
# 1. put your Action1 API credentials in config.json
#    Console -> Settings -> API Credentials -> Client ID + Client Secret
#    set auth.clientId, auth.clientSecret, api.region

# 2. find the organization id once, and store it
python scripts/action1.py orgs --json
#    -> copy an id into defaults.orgId

# 3. verify
python scripts/action1.py config      # effective config, secret masked
python scripts/action1.py whoami      # /me + /enterprise
python scripts/validate_skills.py     # every SKILL.md + manifest is consistent
python lib/action1_client.py          # client smoke test
```

No dependencies: Python 3.10+ standard library, Node 18+ global `fetch`.

## What is in the box

| Path | Purpose |
|---|---|
| `config.json` | **The** configuration: credentials, region, org, guardrails |
| `config.schema.json` | JSON Schema for `config.json` (editor autocomplete + validation) |
| `AGENTS.md` | Entry point for an agent: which skill to load, in what order |
| `skills/manifest.json` | Machine-readable registry of all 12 modules |
| `skills/action1-*/SKILL.md` | One skill per API area |
| `lib/action1_client.py` | Python client (token cache, paging, retries, guardrails) |
| `lib/action1-client.mjs` | Node/edge client for the same config (Vercel-friendly) |
| `scripts/action1.py` | CLI used in every example |
| `scripts/validate_skills.py` | Lints frontmatter, manifest, config, and secret hygiene |
| `docs/api-reference.md` | Endpoint catalogue extracted from the Action1 docs |

## Skill modules

| Skill | Use it for | Risk |
|---|---|---|
| `action1-core` | auth, config, regions, paging, conventions | none |
| `action1-endpoints` | device inventory, groups, remote sessions, deployers | medium |
| `action1-patching` | missing updates, approvals, patch rollout | **high** |
| `action1-vulnerabilities` | CVE exposure, compensating controls | medium |
| `action1-automations` | schedules, instances, action templates | **high** |
| `action1-reporting` | report definitions, data, exports, subscriptions | medium |
| `action1-inventory` | installed software | medium |
| `action1-software-repository` | private packages, versions, uploads | **high** |
| `action1-scripts-and-datasources` | script library, data sources, advanced settings | **high** |
| `action1-access-control` | users, roles, RBAC, orgs, enterprise | **high** |
| `action1-audit` | audit trail and exports | none |
| `action1-subscription` | licensing and usage | low |

## Credentials

Create credentials in the Action1 console: **Settings → API Credentials** → generate
a Client ID and Client Secret. The API uses OAuth 2.0 client-credentials against
`{baseUrl}/oauth2/token`.

**Do not commit a real secret.** Preferred options, in order:

1. Leave `config.json` with placeholders and export the secret in the environment:
   ```bash
   export ACTION1_CLIENT_ID=...
   export ACTION1_CLIENT_SECRET=...
   export ACTION1_ORG_ID=...
   ```
2. Or use the git-ignored overlay `config.local.json`:
   ```json
   { "auth": { "clientSecret": "…" }, "defaults": { "orgId": "…" } }
   ```

Precedence: environment → `config.local.json` → `config.json`.

For Vercel, set the same names as project environment variables; the Node client
picks them up with no code change.

## Regions

| `api.region` | Server |
|---|---|
| `na-2` | `https://app.na-2.action1.com` |
| `na` | `https://app.action1.com` |
| `eu` | `https://app.eu.action1.com` |
| `uk` | `https://app.uk.action1.com` |
| `au` | `https://app.au.action1.com` |

Tokens are region-specific — a token minted on one server is rejected by another. The
Python client keys its token cache by base URL for exactly this reason.

## Guardrails

`config.json` → `guardrails`:

```json
{
  "readOnly": false,
  "requireConfirmationFor": ["DELETE", "PATCH", "POST"],
  "allowedOrgIds": [],
  "blockedPaths": ["/enterprise/request-closure"]
}
```

- `readOnly: true` (or `ACTION1_READ_ONLY=1`) makes the clients refuse every write.
  Use it for analyst, demo, and audit agents.
- `requireConfirmationFor` makes the CLI demand `--yes` before a write method.
- `allowedOrgIds` confines an agent to named tenants — the right setting for MSP agents.
- `blockedPaths` hard-blocks destructive endpoints (account closure).

## CLI

```bash
python scripts/action1.py config
python scripts/action1.py token
python scripts/action1.py whoami
python scripts/action1.py orgs --json
python scripts/action1.py search "chrome"

# raw access to any of the ~100 endpoints
python scripts/action1.py get /endpoints/managed/{orgId} --all --select id,name,status
python scripts/action1.py get /updates/{orgId} -q pageSize=50 --json
python scripts/action1.py post /automations/instances/{orgId} --body apply.json --yes
python scripts/action1.py delete /endpoints/managed/{orgId}/{endpointId} --yes
```

`{orgId}` and `{endpointId}` style placeholders are literal — substitute real ids from
`orgs`/list calls. The CLI does not interpolate them for you.

## Using the skills with an agent

1. Point the agent at `AGENTS.md`.
2. It loads `skills/action1-core/SKILL.md` first (credentials + conventions).
3. It picks the module that matches the user's ask via `skills/manifest.json`.
4. It calls the API through `lib/`, which applies guardrails and paging.
5. Before any write it states method, path, scope, and blast radius, then waits.

Skills are plain Markdown with YAML frontmatter (`name`, `description`, `license`,
`version`) so they work as Claude/IDE agent skills, or as retrieval documents for any
RAG-based assistant.

## Testing

Fully offline — a mock Action1 server exercises auth, paging, writes, and guardrails
with no credentials and no network:

```bash
python -m unittest tests.test_client -v    # 26 tests: auth, paging, guardrails, CLI, package
python scripts/validate_skills.py          # structure + secret hygiene
python tests/mock_action1.py --port 8765   # standalone mock, if you want to poke it by hand
```

Against a real tenant:

```bash
python lib/action1_client.py             # auth + org list (needs credentials)
node --input-type=module -e '
  import { Action1Client } from "./lib/action1-client.mjs";
  const a1 = await Action1Client.fromConfig();
  console.log(a1.baseUrl, (await a1.get("/me")) ? "auth ok" : "no");
'
```

`validate_skills.py` fails the build if a `SKILL.md` loses its frontmatter, if the
manifest points at a missing file, or if `config.json` contains what looks like a real
secret.

## License

MIT. The skills describe the Action1 public API; Action1 and its marks belong to
Action1 Corporation.
