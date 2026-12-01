# Reporting — parameter reference

Source: Action1 API 3.1.0, sections **Reports. Report Definition Objects**,
**Reports. Report Data**, **Report Subscriptions**. Schemas: `Report`,
`Report Category`, `Report Columns`, `Report Columns Aliases`, `Report Data`,
`Report Data Simple`, `Report Data Summary`, `Report Data Details`, `Report Error`,
`Result Page (report)`, `Report PATCH payload`, `Report Subscription`,
`Report Subscription Payload`.

## Report definition

`GET /reports/all` returns categories and/or reports. A `Report` carries:

| Field | Meaning |
|---|---|
| `id` | report id (`weekly_patch_statistics`, custom uuid, …) |
| `name` | display name |
| `category` / `categoryId` | built-in category, or the "custom" category |
| `builtin` | `true` = Action1-maintained, read-only |
| `description` | what it reports |
| `columns` | `Report Columns` — id/name/type per column |
| `dataSourceId` | for custom reports, the underlying data source |

`GET /reports/all/{reportOrCategoryId}` is dual-purpose: pass a category id to list
its reports, or a report id to get that report. Since the same parameter serves both,
inspect the response shape (`reports` array vs single object) rather than assuming.

Custom reports live in the custom category and their ids are **per organization**;
built-in ids are globally unique.

## Custom report create/update

`POST /reports/all/custom` body (`Report PATCH payload` / POST equivalent):

```json
{
  "name": "BitLocker status by department",
  "categoryId": "<custom category id>",
  "dataSourceId": "<data source id>",
  "columns": [
    { "id": "Computer_Name", "name": "Computer" },
    { "id": "Department", "name": "Department" },
    { "id": "Protection_Status", "name": "Protection" }
  ]
}
```

Column ids must match the data source's output columns exactly — copy them from
`GET /data-sources/all/{dataSourceId}` or from a successful run, never from memory.
`Report Columns Aliases` lets a column be renamed for display; the alias is safe,
the `id` is not negotiable.

## Report data

`GET /reportdata/{orgId}/{reportId}/data`

Response is a `Result Page (report)` / `Report Data` object: an array of rows plus
column metadata and paging. Each row has a `reportRowId` used for drilldown.

Key row-level fields to use:

- `reportRowId` — required for `/drilldown` and row-level `/export`
- the column values by column id
- often a timestamp of collection

Because column sets are report-specific, always read the column metadata in the same
response and map by it. A generic `pick()` fallback is fine for well-known reports
(such as the patch statistics reports) but not for custom ones.

`GET /reportdata/{orgId}/{reportId}/errors`

`Report Error` rows: endpoint id/name, error text, timestamp. This is the answer to
"why is my endpoint missing from the report?".

`POST /reportdata/{orgId}/{reportId}/requery`

No body (or an empty one). Triggers re-collection from the endpoints. Returns a
success envelope; the data refresh is asynchronous. Poll `/data` for a newer
timestamp, with a bounded number of attempts.

`GET /reportdata/{orgId}/{reportId}/export`

Returns a binary or text body (CSV, XLSX, or PDF depending on the report). Check
`Content-Type` on the response. In the Python client, `request()` returns a `str`
for non-JSON bodies — write it to disk rather than printing.

`GET /reportdata/{orgId}/{reportId}/data/{reportRowId}/drilldown`

Detail rows behind one summary row (`Report Data Details`).

`GET /reportdata/{orgId}/{reportId}/data/{reportRowId}/export`

Same drilldown, as a file.

## Report subscriptions

`/me/report-subscriptions` — per current user.

Supported `reportId` values: **`weekly_patch_statistics`** and
**`daily_patch_statistics`** only. Anything else is rejected; don't offer it.

`Report Subscription Payload` typical members: `reportId`, `enabled`, a schedule
(frequency + day/time), and recipient/format options. Read an existing subscription
with `GET` before creating one so you match this tenant's exact field names.

`PATCH /me/report-subscriptions/{subscriptionId}` — partial update, e.g. to change
the cadence or pause with `enabled: false`.

`DELETE /me/report-subscriptions/{subscriptionId}` — unsubscribe.

## Paging and volume

- `/data` is paged (`page`, `pageSize`). Use the paginate helper.
- Large exports: write to a file, never inline into an answer.
- `/data` on a big org can take seconds; set a generous timeout for export calls.

## Pitfalls

1. **Report data ≠ live inventory.** It is a snapshot from the last collection.
2. **Empty report, populated fleet** → check `/errors` and requery.
3. **Custom report 404** → wrong org, not a deleted report.
4. **Column drift**: after a data source changes, custom report columns can break
   silently and return blank columns.
5. **Subscription scope**: `/me` only. One call cannot email five people.
6. **Export content type** varies; don't hardcode `.csv`.
