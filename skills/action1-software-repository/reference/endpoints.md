# Software Repository — parameter reference

Source: Action1 API 3.1.0, sections **Software Repository** and **Software
Repository. Upload Installation File**. Schemas: `Software Repository Package`,
`Software Repository Package POST payload`, `Software Repository Package PATCH
payload`, `Software Repository Package (install types)`, `Software Repository Package
(auto uninstall)`, `Software Repository Package (uninstall by id)`, `Windows version`,
`Mac version`, `VersionCommonPayload`, `Additional Action Payload`,
`Match Conflicted Software Repository Package`, `Match Conflicted Version`,
`File Name (cloud)`, `File Name (unc)`.

## Package object

| Field | Meaning |
|---|---|
| `id` | package id (used in every child path) |
| `name` | product name |
| `vendor` / `publisher` | vendor |
| `description` | free text |
| `builtin` | `true` = Action1-maintained, read-only |
| `installTypes` | enum: `msi`, `exe`, `zip` (per `(install types)` schema) |
| `versions[]` | version objects (may be summarised in list responses) |
| `matching` / detection rules | how installed copies are recognised |
| `autoUninstall` | removes previous versions on install where supported |
| `organizationId` | custom packages belong to one org; built-ins are global |

`GET /software-repository/{orgId}` returns built-ins plus that org's private
packages. A built-in package id works from any org; a custom package id does not.

## Create / update package

`POST /software-repository/{orgId}` body (`Software Repository Package POST payload`):

```json
{
  "name": "Example Reader",
  "vendor": "Example Corp",
  "description": "Standard PDF reader",
  "installTypes": ["msi"],
  "matching": { "displayName": "Example Reader" }
}
```

`PATCH /software-repository/{orgId}/{packageId}` takes the PATCH payload: partial
update of name/vendor/description/matching. Changing `matching` re-evaluates every
existing install — a silent fleet-wide inventory shift, so confirm it.

`POST /software-repository/{orgId}/{packageId}/clone` duplicates a package
(including versions, typically without the binaries resolved per version). Cloning a
built-in is the recommended path to a private package with sensible defaults; rename
it immediately so it is not mistaken for the built-in.

## Version objects

Windows (`Windows version`) and macOS (`Mac version`) differ; the shared part is
`VersionCommonPayload`:

| Field | Notes |
|---|---|
| `version` | version string, must be comparable/consistent with existing versions |
| `architecture` | `x86` / `x64` / `arm64` where relevant |
| `installParameters` | silent switches, e.g. `/qn /norestart` or `/S` |
| `uninstallParameters` | needed for clean removal later |
| `detection` | file path / registry key / version rule that proves installation |
| `reboot` | `Reboot` options |
| `fileName` | `File Name (cloud)` (uploaded) or `File Name (unc)` (network share) |
| `additionalActions[]` | pre/post install or uninstall steps |

macOS versions add package-type specifics (`.pkg` / `.dmg`, signing requirements) and
do not use MSI switches.

`POST /software-repository/{orgId}/{packageId}/versions` creates.
`PATCH .../versions/{versionId}` modifies (silent switches, detection, reboot).
`DELETE .../versions/{versionId}` removes it.

`DELETE .../versions/{versionId}/additional-actions/{actionId}` removes one step.

### Additional actions

`Additional Action Payload` union covers running a script, rebooting, stopping a
service, etc., before or after install/uninstall. Keep the count small: each extra
action is another failure surface per endpoint, and they run in order.

## Upload protocol

`POST /software-repository/{orgId}/{packageId}/versions/{versionId}/upload` —
initialise. Body describes the file (name, size). Response gives the upload session
identifier, chunk size, and possibly the accepted offsets/URL.

`PUT /software-repository/{orgId}/{packageId}/versions/{versionId}/upload` — send a
chunk. Body is the binary chunk; headers carry the offset/range and session id
according to the init response.

```python
import os
from lib.action1_client import Action1Client

a1 = Action1Client()
path = "reader-x64.msi"
size = os.path.getsize(path)
session = a1.post(f"/software-repository/{a1.org_id}/{pkg}/versions/{ver}/upload",
                  {"fileName": os.path.basename(path), "fileSize": size})
chunk_size = session.get("chunkSize", 4 * 1024 * 1024)
with open(path, "rb") as handle:
    offset = 0
    while offset < size:
        chunk = handle.read(chunk_size)
        a1.request("PUT", f"/software-repository/{a1.org_id}/{pkg}/versions/{ver}/upload",
                   body=chunk, params={"offset": offset, "uploadId": session.get("uploadId")})
        offset += len(chunk)
```

Adjust the parameter names to whatever the init response actually returned — it is the
contract, not this sketch. Limits: 32 GB maximum; MSI, EXE and ZIP are accepted.

Resume semantics: the server tracks acknowledged bytes; re-sending from the last
acknowledged offset is safe, re-sending a whole file is not (duplicate/conflict).

## Match conflicts

- `GET /software-repository/{orgId}/match-conflicts` — before creating a package.
  Query parameters mirror the matching rule you intend to use (name, version,
  registry path, …). Returns `Match Conflicted Software Repository Package` rows.
- `GET /software-repository/{orgId}/{packageId}/match-conflicts` — before adding a
  version or editing matching rules. Returns `Match Conflicted Version` rows.

A conflict is not an error — it is information: another package already claims this
software. Resolve by reusing that package, or by narrowing your detection rule.

## Deletion

- `DELETE /software-repository/{orgId}/{packageId}` — custom packages only.
- `DELETE .../versions/{versionId}` — deleting a version referenced by an automation
  breaks that automation's next run. Check `GET /automations/schedules/{orgId}` first.
- Removing a package does **not** uninstall it from endpoints. Uninstall is a
  `deployPackage`-style automation with the uninstall action.

## Pitfalls

1. **Windows vs Mac payloads differ.** Sending `/qn` to a macOS package is ignored or
   rejected; branch on platform.
2. **Detection rule errors are invisible until deployment** — a bad rule manifests as
   "installed successfully" then re-install on the next cycle.
3. **Version strings must sort correctly.** `4.2.10` vs `4.2.9` — use a
   vendor-normalised scheme consistently.
4. **ZIP packages need an internal installer path**; a ZIP with two setup files is
   ambiguous and will fail.
5. **Truncated uploads may still finalise.** Compare the reported size with the local
   file size before deploying.
6. **Built-in package ids change across Action1 catalog updates** in rare cases; for
   anything production, prefer a private clone you control.
