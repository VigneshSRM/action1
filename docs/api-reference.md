# Action1 API — endpoint catalogue

Extracted from the official documentation (<https://app.na-2.action1.com/apidocs/>),
which publishes **Action1 API 3.1.0** as an **OAS 3.1** specification served under
the `/api/3.0` path prefix.

Servers (choose with `config.json` → `api.region`):

| Region | Base URL |
|---|---|
| `na-2` — North America 2 | `https://app.na-2.action1.com/api/3.0` |
| `na` — North America | `https://app.action1.com/api/3.0` |
| `eu` — Europe | `https://app.eu.action1.com/api/3.0` |
| `uk` — United Kingdom | `https://app.uk.action1.com/api/3.0` |
| `au` — Australia | `https://app.au.action1.com/api/3.0` |

Auth: OAuth 2.0 client credentials. `POST /oauth2/token` returns an `access_token`
and `expires_in`; send `Authorization: Bearer <access_token>` on every other call.
Credentials are generated in the Action1 console under **Settings → API Credentials**.

The "Skill" column says which `skills/action1-*/SKILL.md` module covers the endpoint.

Legend: **R** = read-only, **W** = write (guardrails apply).

---

## OAuth 2.0

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| W | POST | `/oauth2/token` | Request an OAuth token used by all other calls | `action1-core` |

## Search

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/search/{orgId}` | Find reports, endpoints, and App Store apps (basic details only) | `action1-core` |

---

## Endpoints

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/endpoints/status/{orgId}` | Endpoint status overview | `action1-endpoints` |
| R | GET | `/endpoints/agent-installation/{orgId}/{installType}` | Agent installation URL | `action1-endpoints` |
| R | GET | `/endpoints/managed/{orgId}` | List all endpoints | `action1-endpoints` |
| R | GET | `/endpoints/managed/{orgId}/{endpointId}` | Get one endpoint | `action1-endpoints` |
| W | PATCH | `/endpoints/managed/{orgId}/{endpointId}` | Change endpoint comment or name | `action1-endpoints` |
| W | DELETE | `/endpoints/managed/{orgId}/{endpointId}` | Delete endpoint | `action1-endpoints` |
| W | POST | `/endpoints/managed/{orgId}/{endpointId}/move` | Move endpoint to another organization | `action1-endpoints` |
| R | GET | `/endpoints/managed/{orgId}/{endpointId}/missing-updates` | Missing updates for one endpoint | `action1-endpoints`, `action1-patching` |

### Endpoint groups

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/endpoints/groups/{orgId}` | List groups | `action1-endpoints` |
| W | POST | `/endpoints/groups/{orgId}` | Create group | `action1-endpoints` |
| R | GET | `/endpoints/groups/{orgId}/{groupId}` | Get group | `action1-endpoints` |
| W | PATCH | `/endpoints/groups/{orgId}/{groupId}` | Change group settings / filter | `action1-endpoints` |
| W | DELETE | `/endpoints/groups/{orgId}/{groupId}` | Delete group | `action1-endpoints` |
| R | GET | `/endpoints/groups/{orgId}/{groupId}/contents` | List group members | `action1-endpoints` |
| W | POST | `/endpoints/groups/{orgId}/{groupId}/contents` | Add/remove members manually | `action1-endpoints` |

### Remote sessions

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| W | POST | `/endpoints/managed/{orgId}/{endpointId}/remote-sessions` | Start a remote session | `action1-endpoints` |
| R | GET | `/endpoints/managed/{orgId}/{endpointId}/remote-sessions/{sessionId}` | Get session | `action1-endpoints` |
| W | PATCH | `/endpoints/managed/{orgId}/{endpointId}/remote-sessions/{sessionId}` | Switch monitor | `action1-endpoints` |

### Agent deployment and deployers

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/endpoints/agent-deployment/{orgId}` | Agent Deployment settings | `action1-endpoints` |
| W | PATCH | `/endpoints/agent-deployment/{orgId}` | Update Agent Deployment settings | `action1-endpoints` |
| R | GET | `/endpoints/deployers/{orgId}` | List Deployers | `action1-endpoints` |
| R | GET | `/endpoints/deployer-installation/{orgId}/windowsEXE` | Deployer installation URL | `action1-endpoints` |
| R | GET | `/endpoints/deployers/{orgId}/{deployerId}` | Get a Deployer | `action1-endpoints` |
| W | DELETE | `/endpoints/deployers/{orgId}/{deployerId}` | Delete a Deployer | `action1-endpoints` |

---

## Data Sources

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/data-sources/all` | List data sources | `action1-scripts-and-datasources` |
| W | POST | `/data-sources/all` | Create a data source | `action1-scripts-and-datasources` |
| R | GET | `/data-sources/all/{dataSourceId}` | Get a data source | `action1-scripts-and-datasources` |
| W | PATCH | `/data-sources/all/{dataSourceId}` | Update a custom data source | `action1-scripts-and-datasources` |
| W | DELETE | `/data-sources/all/{dataSourceId}` | Delete a custom data source | `action1-scripts-and-datasources` |

## Script Library

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/scripts/all` | List scripts | `action1-scripts-and-datasources` |
| W | POST | `/scripts/all` | Create a custom script | `action1-scripts-and-datasources` |
| R | GET | `/scripts/all/{scriptId}` | Get a script | `action1-scripts-and-datasources` |
| W | PATCH | `/scripts/all/{scriptId}` | Update a custom script | `action1-scripts-and-datasources` |
| W | DELETE | `/scripts/all/{scriptId}` | Delete a custom script | `action1-scripts-and-datasources` |

## Advanced Settings

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/setting-templates/all` | List setting templates | `action1-scripts-and-datasources` |
| R | GET | `/setting-templates/all/{templateId}` | Get a setting template | `action1-scripts-and-datasources` |
| R | GET | `/settings/all` | List settings | `action1-scripts-and-datasources` |
| W | POST | `/settings/all` | Create a setting | `action1-scripts-and-datasources` |
| R | GET | `/settings/all/{settingId}` | Get setting configuration | `action1-scripts-and-datasources` |
| W | PATCH | `/settings/all/{settingId}` | Update a setting | `action1-scripts-and-datasources` |
| W | DELETE | `/settings/all/{settingId}` | Delete a setting | `action1-scripts-and-datasources` |

---

## Reports (definitions)

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/reports/all` | List reports | `action1-reporting` |
| R | GET | `/reports/all/{reportOrCategoryId}` | List reports in a category, or get one report | `action1-reporting` |
| W | POST | `/reports/all/custom` | Create a custom report | `action1-reporting` |
| W | PATCH | `/reports/all/custom/{reportId}` | Update a custom report | `action1-reporting` |
| W | DELETE | `/reports/all/custom/{reportId}` | Delete a custom report | `action1-reporting` |

## Reports (data)

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/reportdata/{orgId}/{reportId}/data` | Get report rows | `action1-reporting` |
| R | GET | `/reportdata/{orgId}/{reportId}/errors` | Get report errors | `action1-reporting` |
| R | GET | `/reportdata/{orgId}/{reportId}/export` | Export report | `action1-reporting` |
| W | POST | `/reportdata/{orgId}/{reportId}/requery` | Re-query a report | `action1-reporting` |
| R | GET | `/reportdata/{orgId}/{reportId}/data/{reportRowId}/drilldown` | Drill into a row | `action1-reporting` |
| R | GET | `/reportdata/{orgId}/{reportId}/data/{reportRowId}/export` | Export row detail | `action1-reporting` |

## Report subscriptions

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/me/report-subscriptions` | List my subscriptions | `action1-reporting` |
| W | POST | `/me/report-subscriptions` | Create a subscription | `action1-reporting` |
| W | PATCH | `/me/report-subscriptions/{subscriptionId}` | Update a subscription | `action1-reporting` |
| W | DELETE | `/me/report-subscriptions/{subscriptionId}` | Delete a subscription | `action1-reporting` |

Only `weekly_patch_statistics` and `daily_patch_statistics` are supported.

---

## Software Repository

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/software-repository/{orgId}` | List packages | `action1-software-repository` |
| W | POST | `/software-repository/{orgId}` | Create a package | `action1-software-repository` |
| R | GET | `/software-repository/{orgId}/{packageId}` | Get package settings + versions | `action1-software-repository` |
| W | PATCH | `/software-repository/{orgId}/{packageId}` | Update package settings | `action1-software-repository` |
| W | DELETE | `/software-repository/{orgId}/{packageId}` | Delete a custom package | `action1-software-repository` |
| W | POST | `/software-repository/{orgId}/{packageId}/clone` | Clone a package | `action1-software-repository` |
| W | POST | `/software-repository/{orgId}/{packageId}/versions` | Add a version | `action1-software-repository` |
| R | GET | `/software-repository/{orgId}/{packageId}/versions/{versionId}` | Get a version | `action1-software-repository` |
| W | PATCH | `/software-repository/{orgId}/{packageId}/versions/{versionId}` | Modify a version | `action1-software-repository` |
| W | DELETE | `/software-repository/{orgId}/{packageId}/versions/{versionId}` | Delete a version | `action1-software-repository` |
| W | DELETE | `/software-repository/{orgId}/{packageId}/versions/{versionId}/additional-actions/{actionId}` | Delete a pre/post action | `action1-software-repository` |
| R | GET | `/software-repository/{orgId}/match-conflicts` | Matching conflicts before creating a package | `action1-software-repository` |
| R | GET | `/software-repository/{orgId}/{packageId}/match-conflicts` | Matching conflicts when editing a version | `action1-software-repository` |
| W | POST | `/software-repository/{orgId}/{packageId}/versions/{versionId}/upload` | Initialise a resumable upload | `action1-software-repository` |
| W | PUT | `/software-repository/{orgId}/{packageId}/versions/{versionId}/upload` | Upload a chunk | `action1-software-repository` |

Binaries: MSI, EXE, ZIP; up to 32 GB; multi-chunk resumable upload.

## Software Deployment — updates (patches)

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/updates/{orgId}` | List missing updates | `action1-patching` |
| R | GET | `/updates/{orgId}/{packageId}` | List updates for a package | `action1-patching` |
| R | GET | `/updates/{orgId}/{packageId}/versions/{versionId}/endpoints` | Endpoints missing a version | `action1-patching` |
| W | POST | `/updates/{orgId}/approvals` | Manage update approvals (documented as TBD) | `action1-patching` |

## Software Deployment — installed software inventory

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/installed-software/{orgId}/data` | Installed apps | `action1-inventory` |
| W | POST | `/installed-software/{orgId}/requery` | Re-query installed apps | `action1-inventory` |
| R | GET | `/installed-software/{orgId}/errors` | Apps report errors | `action1-inventory` |
| R | GET | `/installed-software/{orgId}/data/{endpointId}` | Installed apps on one endpoint | `action1-inventory` |
| W | POST | `/installed-software/{orgId}/requery/{endpointId}` | Re-query one endpoint | `action1-inventory` |

---

## Automations — schedules

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/automations/schedules/{orgId}` | List schedules | `action1-automations` |
| W | POST | `/automations/schedules/{orgId}` | Create a schedule | `action1-automations` |
| R | GET | `/automations/schedules/{orgId}/{automationId}` | Get a schedule | `action1-automations` |
| W | PATCH | `/automations/schedules/{orgId}/{automationId}` | Update a schedule | `action1-automations` |
| W | DELETE | `/automations/schedules/{orgId}/{automationId}` | Delete a schedule | `action1-automations` |
| R | GET | `/automations/schedules/{orgId}/{automationId}/deployment-statuses` | Deployment statuses | `action1-automations` |
| W | DELETE | `/automations/schedules/{orgId}/{automationId}/actions/{actionId}` | Delete one action | `action1-automations` |

## Automations — instances

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/automations/instances/{orgId}` | List instances | `action1-automations` |
| W | POST | `/automations/instances/{orgId}` | Apply an automation now | `action1-automations` |
| R | GET | `/automations/instances/{orgId}/{automationId}` | Get an instance | `action1-automations` |
| R | GET | `/automations/instances/{orgId}/{instanceId}/endpoint-results` | Per-endpoint results | `action1-automations` |
| R | GET | `/automations/instances/{orgId}/{instanceId}/endpoint-results/{endpointId}/details` | Endpoint detail | `action1-automations` |
| W | POST | `/automations/instances/{orgId}/{instanceId}/stop` | Stop an automation | `action1-automations` |

## Automations — action templates

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/automations/action-templates` | List action templates | `action1-automations` |
| R | GET | `/automations/action-templates/{templateId}` | Get an action template | `action1-automations` |

---

## Diagnostic Logging

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/logs/{orgId}` | Diagnostic logs (product/agent operations) | `action1-audit` |

## Audit Trail

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/audit/events` | Audit records of user actions | `action1-audit` |
| R | GET | `/audit/export` | Export audit trail data | `action1-audit` |
| R | GET | `/audit/events/{id}` | Audit record by id | `action1-audit` |

---

## Subscription

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/subscription/enterprise` | Enterprise license information | `action1-subscription` |
| W | POST | `/subscription/enterprise/trial` | Request/extend a free trial | `action1-subscription` |
| W | POST | `/subscription/enterprise/quote` | Request a quote | `action1-subscription` |

## Subscription — usage statistics

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/subscription/usage/enterprise` | Usage for the enterprise | `action1-subscription` |
| R | GET | `/subscription/usage/organizations` | Usage per organization | `action1-subscription` |
| R | GET | `/subscription/usage/organizations/{orgId}` | Usage for one organization | `action1-subscription` |

---

## Security — users

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/me` | Current user settings | `action1-access-control` |
| W | PATCH | `/me` | Update current user settings | `action1-access-control` |
| R | GET | `/users` | List users | `action1-access-control` |
| W | POST | `/users` | Create user | `action1-access-control` |
| R | GET | `/users/{userId}` | Get user | `action1-access-control` |
| W | PATCH | `/users/{userId}` | Update user | `action1-access-control` |
| W | DELETE | `/users/{userId}` | Delete user | `action1-access-control` |
| R | GET | `/users/{userId}/roles` | Roles assigned to a user | `action1-access-control` |

## Security — enterprise

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/enterprise` | Enterprise settings | `action1-access-control` |
| W | PATCH | `/enterprise` | Update enterprise settings | `action1-access-control` |
| W | POST | `/enterprise/request-closure` | Close the entire enterprise (**blocked in config.json**) | `action1-access-control` |
| W | POST | `/enterprise/revoke-closure` | Revoke account closure | `action1-access-control` |

## Security — organizations

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/organizations` | List organizations | `action1-access-control` |
| W | POST | `/organizations` | Create an organization | `action1-access-control` |
| W | PATCH | `/organizations/{orgId}` | Update organization settings | `action1-access-control` |
| W | DELETE | `/organizations/{orgId}` | Delete an organization | `action1-access-control` |

## Security — RBAC

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/roles` | List roles | `action1-access-control` |
| W | POST | `/roles` | Create a role | `action1-access-control` |
| R | GET | `/roles/{roleId}` | Get a role | `action1-access-control` |
| W | PATCH | `/roles/{roleId}` | Update a role | `action1-access-control` |
| W | DELETE | `/roles/{roleId}` | Delete a role | `action1-access-control` |
| W | POST | `/roles/{roleId}/clone` | Clone a role | `action1-access-control` |
| R | GET | `/roles/{roleId}/users` | Users in a role | `action1-access-control` |
| W | POST | `/roles/{roleId}/users/{userId}` | Assign a user to a role | `action1-access-control` |
| W | DELETE | `/roles/{roleId}/users/{userId}` | Unassign a user from a role | `action1-access-control` |
| R | GET | `/permissions` | List permission templates | `action1-access-control` |

---

## Vulnerability Management

| | Method | Path | Purpose | Skill |
|---|---|---|---|---|
| R | GET | `/vulnerabilities/{orgId}` | Vulnerable software in the org | `action1-vulnerabilities` |
| R | GET | `/vulnerabilities/{orgId}/{cveId}/endpoints` | Endpoints affected by a CVE | `action1-vulnerabilities` |
| R | GET | `/vulnerabilities/{orgId}/{cveId}` | CVE detail in org context | `action1-vulnerabilities` |
| R | GET | `/CVE-descriptions/{cveId}` | CVE detail, no org context | `action1-vulnerabilities` |
| R | GET | `/vulnerabilities/{orgId}/{cveId}/remediations` | Past remediation records | `action1-vulnerabilities` |
| W | POST | `/vulnerabilities/{orgId}/{cveId}/remediations` | Document a compensating control | `action1-vulnerabilities` |
| W | PATCH | `/vulnerabilities/{orgId}/{cveId}/remediations/{remediationId}` | Update a record | `action1-vulnerabilities` |
| W | DELETE | `/vulnerabilities/{orgId}/{cveId}/remediations/{remediationId}` | Delete a record | `action1-vulnerabilities` |

---

## Schema index

The specification defines these component schemas (grouped for navigation):

**Auth & core** — `OAuth`, `Base`, `Success`, `Extended success`, `Error`,
`Result Page`, `Result Page (abridged)`, `Result Page (report)`.

**Endpoints** — `Endpoint`, `Endpoint ID`, `Endpoint Name`, `Endpoint Status`,
`Endpoint Status Attribute`, `Online Statuses`, `Endpoint (In Group)`,
`Endpoint Group`, `Endpoint Group PATCH payload`, `Endpoint Group Content POST
payload`, `Endpoint Group Content DELETE payload`, `Endpoint Group Contents payload`,
`Group Filter`, `Group Filter (custom attribute)`, `Group filter (exact match)`,
`Group Filter (wildcard)`, `Group Filter (IP address)`, `Group Filter (member of)`,
`Group Filter (memory)`, `Group Filter (time)`, `Group Filters`,
`Endpoint Custom Attribute`, `Agent Deployment`, `Agent Deployment Payload`,
`Agent download URL`, `Deployer`, `Remote Session`.

**Automation** — `Automation Schedule`, `Automation Schedule Payload`,
`Automation Instance`, `Automation Instance Payload`, `Automation Instance Results`,
`Automation Instance Endpoint Details`, `Action`, `Action Template`,
`Action Template ID`, `Additional Action Payload`, `Run Script`, `Run Script Base`,
`Run Script (from library)`, `Run Script (manual)`, `Deploy Package`,
`Deploy Update`, `Deploy Update (all)`, `Deploy Update (by filters)`,
`Deploy Update (specified updates)`, `Deploy Update (ring updates)`,
`Update Previous Ring`, `DeployUpdateApprovalParams`, `Approval Package`,
`Approval Statuses`, `Deployment Status`, `Reboot`, `Reboot Options`,
`Reboot Required`, `Uninstall Package`.

**Software** — `Software Repository Package`, `Software Repository Package POST
payload`, `Software Repository Package PATCH payload`, `Software Repository Package
(install types)`, `Software Repository Package (uninstall by id)`, `Software
Repository Package (auto uninstall)`, `Software Repository Package missing update`,
`Windows version`, `Windows version POST payload`, `Windows version PATCH payload`,
`Mac version`, `Mac version POST payload`, `Mac version PATCH payload`,
`VersionCommonPayload`, `Match Conflicted Software Repository Package`,
`Match Conflicted Version`, `File Name (cloud)`, `File Name (unc)`,
`FileNameCloudMac`, `Platform`, `OS`, `OSWindows`, `OSMac`,
`Endpoint missing update`, `Windows missing update`, `Mac missing update`,
`Update Types`, `Update Statuses`.

**Inventory & reports** — `Installed Software (fields)`, `Installed Software (report
data)`, `Installed Software Endpoints`, `Report`, `Report Category`, `Report Columns`,
`Report Columns Aliases`, `Report Data`, `Report Data Simple`, `Report Data Summary`,
`Report Data Details`, `Report Error`, `Report PATCH payload`,
`Report Subscription`, `Report Subscription Payload`, `Data Source`,
`Data Source Payload`, `Script`, `Script POST payload`, `Script PATCH payload`,
`Script Params`.

**Security** — `User`, `UserCommonPayload`, `User PATCH payload`,
`Interactive Action1 User GET/PATCH/POST payload`, `Interactive SSO User
POST/PATCH payload`, `InteractiveUserCommonPayload`, `API User GET/PATCH/POST
payload`, `MFA`, `MFA (setup)`, `Role`, `Role POST payload`, `Role Permission`,
`Role Permission Restrictions`, `Role Permission Scope`, `Role Users POST payload`,
`Permission Template ID`, `Security Role (ids)`, `Security Role (names)`,
`Security Severities`, `Enterprise`, `Enterprise Patch payload`,
`Enterprise Request`, `Enterprise Approval status`, `Enterprise Package Scope`,
`Organization`, `Organization Payload`, `Organization Approval status`,
`Organization Package Scope`.

**Everything else** — `CVE`, `Cve Origin`, `Cve Origin Extended`, `Vulnerability`,
`Vulnerability (available updates)`, `Vulnerability (software)`,
`Vulnerability (endpoint)`, `Vulnerabilities Statuses`, `Remediation`,
`Remediation POST Payload`, `Remediation PATCH Payload`, `Audit Event`, `Log`,
`Log Levels`, `Reset Cache`, `Advanced Setting`, `Advanced Setting POST payload`,
`Advanced Setting PATCH payload`, `Advanced Setting Scope`,
`Advanced Setting Template`, `Advanced Setting Template (default)`, `Subscription`,
`Subscription POST Payload`, `Subscription Quote POST Payload`,
`Subscription (usage)`, `Group Filter (…)#`.

> Schema member names occasionally drift between Action1 releases. Every skill
> therefore instructs the agent to read a live object and mirror it rather than
> trusting a remembered field list — that is deliberate.
