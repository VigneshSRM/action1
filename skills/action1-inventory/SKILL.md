---
name: action1-inventory
description: Query Action1 installed-software inventory. Use it to find every application installed across an organization, list what is installed on one endpoint, check for a specific application or version (license audits, EOL/EOS checks, "who has X installed"), trigger a fresh inventory requery, and read inventory collection errors for devices that reported nothing.
license: MIT
version: 1.0.0
metadata:
  api_version: "3.0"
  section: Software Deployment. Installed Software Inventory
---

# Action1 Installed Software Inventory

Read `skills/action1-core/SKILL.md` first. Read-only unless you call `requery`.

## Read

```bash
# everything installed across the org (paged — this is big)
python scripts/action1.py get /installed-software/{orgId}/data --all --json

# one device
python scripts/action1.py get /installed-software/{orgId}/data/{endpointId} --json

# devices that failed to report
python scripts/action1.py get /installed-software/{orgId}/errors --json
```

| Method | Path | Purpose |
|---|---|---|
| GET | `/installed-software/{orgId}/data` | Org-wide installed software |
| GET | `/installed-software/{orgId}/data/{endpointId}` | Software on one endpoint |
| GET | `/installed-software/{orgId}/errors` | Collection errors |
| POST | `/installed-software/{orgId}/requery` | Re-collect for the org |
| POST | `/installed-software/{orgId}/requery/{endpointId}` | Re-collect for one endpoint |

## Volume discipline (important)

The org-wide call can return tens of thousands of rows. Do not dump it. Always:

1. Page with `--max-items` / `paginate(max_items=…)` for exploratory work.
2. Aggregate before answering.
3. If the operator wants the raw file, use an export path (`action1-reporting`) rather
   than printing rows.

```python
from collections import Counter
from lib.action1_client import Action1Client, pick, rows

a1 = Action1Client()
apps = rows(a1.get(f"/installed-software/{a1.org_id}/data", pageSize=1000))
by_name = Counter(str(pick(a, "name", "softwareName", "productName", default="?")).lower() for a in apps)
print(len(apps), "install records;", by_name.most_common(10))
```

## Common questions → recipes

### "Who has App X installed?"

```python
target = "example reader"
hits = [a for a in apps if target in str(pick(a, "name", "softwareName", default="")).lower()]
by_endpoint = {}
for hit in hits:
    key = pick(hit, "endpointName", "computerName", "endpointId", default="?")
    by_endpoint.setdefault(key, []).append(pick(hit, "version"))
```

Report: number of endpoints, the version histogram, and the outliers.

### "Are we licensed correctly / how many seats of X?"

Count **distinct endpoints**, never rows. Duplicate install records are normal
(32-bit + 64-bit, per-user installs). Then check `GET /vulnerabilities/{orgId}` and
`GET /updates/{orgId}` for exposure on that app.

### "Which apps are EOL / unsupported versions?"

Filter by version and compare against a list you state explicitly. Action1 gives you
the data; the EOL judgement comes from the vendor — never invent an EOL date.

### "An endpoint is missing from inventory"

Read `/errors`. If it's absent there, the endpoint is likely offline
(`action1-endpoints` → `lastSeen`). If it's present with an error, quote the message.
Then `POST .../requery/{endpointId}` once and re-read after a reasonable wait.

## Requery

```bash
python scripts/action1.py post /installed-software/{orgId}/requery --yes
python scripts/action1.py post /installed-software/{orgId}/requery/{endpointId} --yes
```

- Prefer the **per-endpoint** requery. It is cheap, targeted, and answers the question.
- The org-wide requery touches every agent — a write on your guardrails list, and
  noisy on a large fleet.
- Requery is async: data appears as agents check in. Offline endpoints will not
  update, no matter how many times you requery.

## Relationship to other skills

| Need | Skill |
|---|---|
| Is this app vulnerable? | `action1-vulnerabilities` |
| Is this app patched? | `action1-patching` |
| Install/upgrade/remove it | `action1-software-repository` + `action1-automations` |
| Scheduled inventory report | `action1-reporting` |

## Guardrails & pitfalls

1. `POST .../requery` is a write; confirm it, and say "org-wide" when it is.
2. Never sum rows to produce a device count — deduplicate by endpoint id.
3. Software names are inconsistent across publishers ("Microsoft Edge" vs "Edge");
   match case-insensitively and offer the near-misses you found rather than a bare zero.
4. Inventory is per-agent-report, so `lastSeen` gates freshness: state the oldest
   endpoint check-in in any fleet-wide answer.
5. Uninstalls leave stale entries until the next collection — cross-check with
   `action1-endpoints` for offline devices before declaring software gone.

Field-level notes: `/installed-software/{orgId}/data` returns the
`Installed Software (report data)` schema (`Installed Software (fields)`); row field
names differ slightly between Windows and macOS, so read with `pick()` fallbacks
(`name`/`softwareName`, `version`/`displayVersion`, `endpointName`/`computerName`,
`publisher`/`vendor`).
