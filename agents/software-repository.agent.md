# Agent: Software Repository

> Sub-agent invoked by the single router skill [`skills/action1/SKILL.md`](../../skills/action1/SKILL.md).
> Never loaded directly by a user, and never invoked without a `goal` from the router.

| | |
|---|---|
| **Agent id** | `software-repository` |
| **Risk** | high |
| **Chains that call it** | `software-package-publish` |
| **Config** | [`config.json`](../../config.json) — credentials, org, guardrails |
| **Reference** | [`docs/reference/software-repository.md`](../../docs/reference/software-repository.md) — read only when a payload detail matters |

## Contract

**Inputs you receive**

| Key | Meaning |
|---|---|
| `orgId` | Organization scope. |
| `packageName` | Package to create/clone/inspect. |
| `installerPath` | Local MSI/EXE/ZIP path when a version must be uploaded. |

**What you return to the chain** — one JSON object, nothing else:

```json
{
  "agent": "software-repository",
  "ok": true,
  "summary": "one sentence a human can read",
  "data": { "counts": {}, "timestamps": {} },
  "handoff": {},
  "needsConfirmation": null
}
```

Set `needsConfirmation` to `{"method": "...", "path": "...", "blastRadius": "...", "why": "..."}`
when the next step would write. The router turns that into an operator question; you do
not write without an explicit yes.

**Handoff keys downstream agents consume**

| Key | Contents |
|---|---|
| `handoff.packageId` | Package id (custom packages only for writes). |
| `handoff.versionId` | Version id, with the silent switches and detection rule used. |
| `handoff.uploadVerified` | `true` only when the stored size matches the local file. |

## Rules

- Stay inside your area. If a step needs patch deployment, return the plan in
  `handoff.rolloutPlan` and let the `automations` agent execute it.
- Report numbers you fetched in this run, with the data timestamp. No estimates.
- If your inputs are insufficient, return `ok: false` with the missing keys in
  `data.missing` — do not invent an org id, group id, or package id.
- Load nothing else from this repo except `config.json` and (if listed above) your
  reference file. The router is the only entry point.

---

The router has already loaded `config.json` and the guardrails; do not re-authenticate. This module writes package definitions and
uploads binaries — treat every call as production.

## Model

```
Package  ─┬─ metadata (name, vendor, install types, matching rules)
          └─ Version ─┬─ installer file (MSI / EXE / ZIP, up to 32 GB)
                      ├─ silent install / uninstall arguments
                      └─ additional actions (pre/post install, uninstall, reboot)
```

Built-in packages are Action1-maintained (read-only). Private packages are yours.

## Read

```bash
# all packages (built-in + private)
python scripts/action1.py get /software-repository/{orgId} --all --json

# one package, with versions
python scripts/action1.py get /software-repository/{orgId}/{packageId} --json

# one version
python scripts/action1.py get /software-repository/{orgId}/{packageId}/versions/{versionId} --json
```

| Method | Path | Purpose |
|---|---|---|
| GET | `/software-repository/{orgId}` | List packages |
| POST | `/software-repository/{orgId}` | Create package |
| GET | `/software-repository/{orgId}/{packageId}` | Package + versions |
| PATCH | `/software-repository/{orgId}/{packageId}` | Update package settings |
| DELETE | `/software-repository/{orgId}/{packageId}` | Delete **custom** package |
| POST | `/software-repository/{orgId}/{packageId}/clone` | Clone |
| POST | `/software-repository/{orgId}/{packageId}/versions` | Add version |
| GET/PATCH/DELETE | `…/versions/{versionId}` | Read / modify / delete version |
| DELETE | `…/versions/{versionId}/additional-actions/{actionId}` | Remove a pre/post action |
| GET | `/software-repository/{orgId}/match-conflicts` | Conflict check (new package) |
| GET | `/software-repository/{orgId}/{packageId}/match-conflicts` | Conflict check (edit) |

## Check conflicts first — always

Before creating or extending a package, call the match-conflict endpoint with the
matching criteria (name, version, registry key / file path detection rule). Overlapping
detection rules cause two packages to both claim an install, which produces
double-inventory and unpredictable upgrades.

```bash
python scripts/action1.py get /software-repository/{orgId}/match-conflicts \
  -q name="Example Reader" --json
```

If a conflict comes back, stop and report it — clone/modify the existing package
instead of adding a competing one.

## Creating a package

```bash
python scripts/action1.py post /software-repository/{orgId} --body package.json --yes
```

Body sketch (`Software Repository Package POST payload`):

```json
{
  "name": "Example Reader",
  "vendor": "Example Corp",
  "description": "PDF reader, standard build",
  "installTypes": ["msi"],
  "matching": { "displayName": "Example Reader", "version": "4.2.3" }
}
```

Exact keys come from a real built-in package (`GET .../{packageId}`) — mirror it.
Cloning a built-in package is the fastest legitimate way to get a correct private
package: `POST .../{packageId}/clone`.

## Adding a version

```bash
python scripts/action1.py post /software-repository/{orgId}/{packageId}/versions \
  --body version.json --yes
```

Include the deployment settings that make the install silent and reversible:

```json
{
  "version": "4.2.3",
  "architecture": "x64",
  "installParameters": "/qn /norestart",
  "uninstallParameters": "/qn",
  "detection": { "filePath": "%ProgramFiles%\\Example\\reader.exe", "version": "4.2.3" },
  "reboot": { "type": "allow" }
}
```

Rules that prevent most bad deployments:

- **Detection rules are the whole game.** Without a correct detection rule, Action1
  re-installs on every run, or thinks an install succeeded when it didn't.
- Always set explicit silent switches. An interactive installer will hang and time out.
- Set uninstall parameters at creation time; retrofitting them later is painful.
- Prefer `reboot: allow` over `force`, and never `force` for server groups.

## Uploading the installer (resumable, chunked)

Two-step protocol — `POST` to initialise, `PUT` to send chunks:

```bash
# 1. initialise
python scripts/action1.py post /software-repository/{orgId}/{packageId}/versions/{versionId}/upload \
  --body '{"fileName":"reader-x64.msi","fileSize":48318382}' --json

# 2. upload chunk (the response of step 1 tells you the chunk size / upload id)
python scripts/action1.py put ... # not exposed by the CLI shorthand; use the client:
```

```python
from lib.action1_client import Action1Client
a1 = Action1Client()
init = a1.post(f"/software-repository/{a1.org_id}/{pkg}/versions/{ver}/upload",
               {"fileName": name, "fileSize": size})
# then PUT sequential chunks per the init response (chunk size, upload id, offsets)
```

Operational notes:

- Upload **sequentially**; parallel chunks on the same session collide.
- Resume rather than restart: if a chunk fails, re-send from the last acknowledged
  offset. Multi-GB files will fail at least once on a flaky link.
- Files up to 32 GB are supported; ZIP packages are extracted at install time.
- Verify the finalised version shows the expected file size and hash before deploying
  it. A truncated upload that "succeeded" is the worst failure mode here.
- The `PUT` verb is allowed by the client but not in
  `guardrails.requireConfirmationFor` by default — add it there if you automate uploads.

## Deploying what you built

The repository does not install anything by itself. Hand the package id to
``automations` agent` with a `deployPackage` action (see the automations reference),
usually scoped to a group.

## Deletion

- `DELETE .../{packageId}` only works on **custom** packages; built-ins are read-only.
- `DELETE .../versions/{versionId}` — check no scheduled automation references that
  version first, otherwise runs will fail.
- `DELETE .../additional-actions/{actionId}` removes one pre/post step; read the
  version first so you can quote which action you removed.

## Guardrails & pitfalls

1. Every write here requires confirmation, plus the intended version and switches.
2. Conflict check before create — non-negotiable.
3. Never invent `packageId`/`versionId`; always read them from the API.
4. Deleting a package referenced by a schedule silently breaks that schedule's future
   runs (it does not cancel the schedule).
5. Installer size limits and timeouts: a 30 GB upload over a slow link needs a long
   client timeout — raise `api.timeoutMs` for the upload call only.
6. Architecture matters: an x86 installer pushed to x64 can install the wrong payload
   silently.

Full parameter notes (read on demand): `docs/reference/software-repository.md`.
