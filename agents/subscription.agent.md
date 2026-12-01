# Agent: Subscription

> Sub-agent invoked by the single router skill [`skills/action1/SKILL.md`](../../skills/action1/SKILL.md).
> Never loaded directly by a user, and never invoked without a `goal` from the router.

| | |
|---|---|
| **Agent id** | `subscription` |
| **Risk** | low |
| **Chains that call it** | `health-check`, `license-review` |
| **Config** | [`config.json`](../../config.json) — credentials, org, guardrails |
| **Reference** | none — this brief is complete |

## Contract

**Inputs you receive**

| Key | Meaning |
|---|---|
| `goal` | "how many seats", "is the trial ending", "per-org growth". |

**What you return to the chain** — one JSON object, nothing else:

```json
{
  "agent": "subscription",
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
| `handoff.licensed` | Licensed seat count. |
| `handoff.used` | Currently managed endpoints. |
| `handoff.peak` | Peak in the billing window, with the date it occurred. |

## Rules

- Stay inside your area. If a step needs patch deployment, return the plan in
  `handoff.rolloutPlan` and let the `automations` agent execute it.
- Report numbers you fetched in this run, with the data timestamp. No estimates.
- If your inputs are insufficient, return `ok: false` with the missing keys in
  `data.missing` — do not invent an org id, group id, or package id.
- Load nothing else from this repo except `config.json` and (if listed above) your
  reference file. The router is the only entry point.

---

The router has already loaded `config.json` and the guardrails; do not re-authenticate.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/subscription/enterprise` | License information |
| POST | `/subscription/enterprise/trial` | Request/start a free trial or extension |
| POST | `/subscription/enterprise/quote` | Request a price quote |
| GET | `/subscription/usage/enterprise` | Usage across the enterprise |
| GET | `/subscription/usage/organizations` | Usage per organization |
| GET | `/subscription/usage/organizations/{orgId}` | Usage for one organization |

```bash
python scripts/action1.py get /subscription/enterprise --json
python scripts/action1.py get /subscription/usage/enterprise --json
python scripts/action1.py get /subscription/usage/organizations --json
```

## How to interpret the numbers

`Subscription` carries plan/edition, licensed seat count, trial state and expiry.
`Subscription (usage)` carries *consumed* seats — typically "endpoints managed" over a
billing window, possibly with a high-water mark and a daily series.

Always separate the three quantities and label them:

- **Licensed** — what the contract allows.
- **Used** — what is managed right now.
- **Peak** — the highest observed count in the window (this is what overage bills on).

A tenant can look fine on "used" and still be over on "peak". If the response includes
a series, compute the peak yourself and state the date it occurred.

## Answering the usual questions

**"How many seats are we using?"**
→ `/subscription/usage/enterprise`. Report used / licensed / peak, plus percentage.
Note that stale or offline agents still count as managed endpoints.

**"Which MSP client is growing fastest?"**
→ `/subscription/usage/organizations`, then rank by endpoint count. Name orgs by
`name` and `id` together.

**"When does the trial end?"**
→ `/subscription/enterprise` → trial fields. Give the date and the days remaining, and
say what happens at expiry only if the API states it — don't speculate about billing.

**"Get us a quote."**
→ `POST /subscription/enterprise/quote` with the payload the `Subscription Quote POST
Payload` schema documents (seat count, term, contact details). This sends a request to
Action1 sales — confirm the numbers **and** the contact address with the operator
before sending. Read `/subscription/enterprise` first so the quote quantity matches
reality.

## Writes

`/trial` and `/quote` are the only writes here, and both are externally visible
(Action1 receives them, sales may follow up).

- Confirm seat numbers and contact details first.
- Do not request a trial for a tenant that already has a paid subscription without
  saying so — the request may be rejected or may confuse an account manager.
- One request per intent; don't retry a `quote` POST because of a timeout without first
  checking whether the previous one landed (read `/subscription/enterprise` again).

## Guardrails & pitfalls

1. Usage numbers lag: they are computed periodically, so "today" may be missing.
2. Deleting endpoints reduces *used* but not *peak* for the current window.
3. Trial extension eligibility is server-side; a 200 on the POST is not proof the trial
   was extended — re-read `/subscription/enterprise` and show the new date.
4. Currency, tax and payment method are console concerns; this API does not expose
   invoices.
5. Conventional reminder: seat/licence questions are frequently attached to a
   decommissioning request. Pair the answer with ``endpoints` agent` (how many endpoints
   are actually live) so the operator sees where seats are being wasted.
