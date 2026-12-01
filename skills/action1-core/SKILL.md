---
name: action1-core
description: Foundation skill for the Action1 REST API. Use it to load credentials from config.json, obtain an OAuth bearer token, pick the right regional server, resolve the organization id, page through list endpoints, and apply write guardrails. Load this skill before any other action1-* skill, and whenever the user asks about Action1 API keys, client ids, client secrets, regions, or "how do I connect to Action1".
license: MIT
version: 1.0.0
metadata:
  api_version: "3.0"
  docs: https://app.na-2.action1.com/apidocs/
  config: ./config.json
---

# Action1 Core (auth, config, conventions)

Everything below assumes the repository root. One file — `config.json` — holds the
credentials and defaults for **all** Action1 skill modules.

## 1. Read configuration before anything else

```bash
python scripts/action1.py config        # effective config, secret masked
```

Key fields:

| Field | Meaning |
|---|---|
| `api.region` | `na-2`, `na`, `eu`, `uk`, `au` |
| `api.baseUrl` | e.g. `https://app.na-2.action1.com/api/3.0` |
| `auth.clientId` / `auth.clientSecret` | Action1 API credentials |
| `auth.tokenUrl` | normally `{baseUrl}/oauth2/token` |
| `defaults.orgId` | organization used wherever a path says `{orgId}` |
| `guardrails.readOnly` | `true` blocks every POST/PATCH/PUT/DELETE |
| `guardrails.requireConfirmationFor` | methods the agent must confirm first |

Regional servers (pick the one matching the tenant — a token from one region is
not valid on another):

| Region | Server |
|---|---|
| `na-2` | `https://app.na-2.action1.com` |
| `na` | `https://app.action1.com` |
| `eu` | `https://app.eu.action1.com` |
| `uk` | `https://app.uk.action1.com` |
| `au` | `https://app.au.action1.com` |

Precedence: **environment variables > `config.local.json` > `config.json`**.
`ACTION1_CLIENT_ID`, `ACTION1_CLIENT_SECRET`, `ACTION1_ORG_ID`, `ACTION1_BASE_URL`,
`ACTION1_ACCESS_TOKEN`, `ACTION1_READ_ONLY` all override the file.

> Credentials are created in the Action1 console under **Settings → API
> Credentials** (Client ID + Client Secret). They are tenant-wide, not per user.
> Never echo a client secret: `scripts/action1.py config` masks it, and the client
> redacts it from every error message.

## 2. Authenticate

OAuth 2.0 client-credentials, form-encoded:

```bash
curl -s -X POST "https://app.na-2.action1.com/api/3.0/oauth2/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "grant_type=client_credentials&client_id=$ACTION1_CLIENT_ID&client_secret=$ACTION1_CLIENT_SECRET"
# => {"access_token": "...", "expires_in": 3600, "token_type": "Bearer"}
```

Every later call sends `Authorization: Bearer <access_token>`.

Use the client so the token is cached and refreshed automatically
(`.cache/action1-token.json`, 0600, git-ignored, refreshed 120s before expiry):

```bash
python scripts/action1.py token          # prints a live token
```

If you get `401`, call `token(force=True)` once — the clients already retry a
401 exactly once after refreshing. A second 401 means the credentials or the
region are wrong, not that the token is stale.

## 3. Resolve the organization

Nearly every collection is scoped by `{orgId}`.

```bash
python scripts/action1.py orgs --json
```

Then store the id in `config.json` → `defaults.orgId`. `client.resolve_org()`
accepts an id, an exact organization name, or nothing (uses the default).

## 4. Call the API

```bash
# one page
python scripts/action1.py get /endpoints/managed/{orgId} --limit 5 --select id,name,status

# every page, filtered
python scripts/action1.py get /endpoints/managed/{orgId} --all -q status=online --json

# anything not wrapped by the CLI
python scripts/action1.py get "/installed-software/{orgId}/data" -q pageSize=50 --json
```

From Python:

```python
from lib.action1_client import Action1Client, pick, rows

a1 = Action1Client()  # loads config.json automatically
for endpoint in a1.paginate(f"/endpoints/managed/{a1.org_id}", page_size=100):
    print(pick(endpoint, "id"), pick(endpoint, "name"), pick(endpoint, "status"))
```

From Node / Vercel:

```js
import { Action1Client, rows } from "./lib/action1-client.mjs";
const a1 = await Action1Client.fromConfig();
const list = rows(await a1.get(`/endpoints/managed/${a1.orgId}`));
```

## 5. Response conventions

- **IDs are opaque strings.** Never construct one, never regex-validate one, always
  echo the value the API returned.
- **List envelopes vary by endpoint** (`items`, `content`, `data`, `rows`, …).
  Never hardcode a key: use `rows(payload)` and `total(payload)` from the client.
- **Paging** is `page` (0-based) + `pageSize`. Use `paginate()`; stop when a short
  page arrives. Do not trust a total to mean "there are only N pages" when filters
  are applied.
- **Dates** are ISO-8601 UTC. Report them as returned; convert only for display.
- **Errors** arrive as a JSON body with a message and often a code. Surface the
  message verbatim; do not retry 4xx (except 401-once and 429-with-backoff, which
  the client already handles).

## 6. Guardrails (non-negotiable)

Before any `POST`/`PATCH`/`DELETE`:

1. State the exact method, path, org, and target ids.
2. State the blast radius in plain language ("this deploys KB5034441 to 43 endpoints").
3. Wait for explicit operator confirmation (`--yes` on the CLI).
4. Never batch destructive changes in a loop without per-batch confirmation.

`guardrails.readOnly: true` makes the client refuse writes outright — useful for
demo, audit, and read-only analyst agents. `guardrails.blockedPaths` blocks paths
such as `/enterprise/request-closure` even for an admin agent.

## 7. Minimal health check

```bash
python scripts/action1.py whoami        # /me + /enterprise → proves auth + region
python scripts/action1.py config        # proves the file is wired correctly
python scripts/validate_skills.py       # proves every SKILL.md and the manifest parse
```

## Next skills

`action1-endpoints`, `action1-patching`, `action1-vulnerabilities`,
`action1-automations`, `action1-reporting`, `action1-inventory`,
`action1-software-repository`, `action1-scripts-and-datasources`,
`action1-access-control`, `action1-audit`, `action1-subscription`.
Each is listed in `skills/manifest.json` with its triggers and risk level.
