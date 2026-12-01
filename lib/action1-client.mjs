/**
 * Action1 API client for Node 18+ / Vercel / edge runtimes.
 *
 * Reads the SAME config.json as the Python client, so one file configures every
 * AI module in this repo. Zero dependencies — global fetch + node:fs only.
 *
 *   import { Action1Client } from "./lib/action1-client.mjs";
 *   const a1 = await Action1Client.fromConfig();
 *   const endpoints = await a1.paginate(`/endpoints/managed/${a1.orgId}`);
 *
 * Env overrides: ACTION1_CONFIG, ACTION1_BASE_URL, ACTION1_CLIENT_ID,
 * ACTION1_CLIENT_SECRET, ACTION1_ORG_ID, ACTION1_ACCESS_TOKEN, ACTION1_READ_ONLY=1
 */

const REGIONS = {
  "na-2": "https://app.na-2.action1.com",
  na: "https://app.action1.com",
  eu: "https://app.eu.action1.com",
  uk: "https://app.uk.action1.com",
  au: "https://app.au.action1.com",
};

const API_VERSION = "3.0";
const WRITE_METHODS = new Set(["POST", "PATCH", "PUT", "DELETE"]);

export class Action1Error extends Error {
  constructor(message, { status = null, body = null } = {}) {
    super(message);
    this.name = "Action1Error";
    this.status = status;
    this.body = body;
  }
}

/** Return the array of records from any Action1 list response. */
export function rows(payload) {
  if (!payload) return [];
  if (Array.isArray(payload)) return payload;
  if (typeof payload !== "object") return [];
  const preferred = ["items", "content", "data", "rows", "records", "results", "value", "list"];
  for (const key of preferred) {
    const value = payload[key];
    if (Array.isArray(value)) return value;
    if (value && typeof value === "object") {
      const nested = rows(value);
      if (nested.length) return nested;
    }
  }
  for (const value of Object.values(payload)) {
    if (Array.isArray(value) && value.length && typeof value[0] === "object") return value;
  }
  return [];
}

/** Best-effort total count for a paged response. */
export function total(payload) {
  if (!payload || typeof payload !== "object") return null;
  for (const key of ["total", "totalCount", "totalItems", "count"]) {
    if (typeof payload[key] === "number") return payload[key];
  }
  for (const value of Object.values(payload)) {
    if (value && typeof value === "object") {
      const found = total(value);
      if (found !== null) return found;
    }
  }
  return null;
}

export class Action1Client {
  constructor(config) {
    this.config = config;
    this.api = config.api ?? {};
    this.auth = config.auth ?? {};
    this.defaults = config.defaults ?? {};
    this.guardrails = config.guardrails ?? {};
    this.tokenValue = null;
    this.tokenExpiry = 0;
  }

  /** Load config.json (+ config.local.json overlay) and apply env overrides. */
  static async fromConfig(path = process.env.ACTION1_CONFIG) {
    const { readFile } = await import("node:fs/promises");
    const { fileURLToPath } = await import("node:url");
    const { dirname, join, resolve } = await import("node:path");
    const configPath =
      path ?? join(dirname(dirname(fileURLToPath(import.meta.url))), "config.json");

    const read = async (p) => JSON.parse(await readFile(p, "utf8"));
    let config = await read(configPath);
    try {
      config = deepMerge(config, await read(configPath.replace(/\.json$/, ".local.json")));
    } catch {
      /* config.local.json is optional */
    }

    const api = (config.api ??= {});
    const auth = (config.auth ??= {});
    const defaults = (config.defaults ??= {});

    let baseUrl = process.env.ACTION1_BASE_URL || api.baseUrl || "";
    if (!baseUrl || baseUrl.startsWith("PASTE")) {
      baseUrl = `${REGIONS[api.region ?? "na-2"]}/api/${API_VERSION}`;
    }
    api.baseUrl = baseUrl.replace(/\/$/, "");
    auth.tokenUrl = api.baseUrl + "/oauth2/token";
    api.timeoutMs ??= 30000;
    api.maxRetries ??= 3;
    api.userAgent ??= "action1-agent-skills/1.0";

    if (process.env.ACTION1_CLIENT_ID) auth.clientId = process.env.ACTION1_CLIENT_ID;
    if (process.env.ACTION1_CLIENT_SECRET) auth.clientSecret = process.env.ACTION1_CLIENT_SECRET;
    if (process.env.ACTION1_ORG_ID) defaults.orgId = process.env.ACTION1_ORG_ID;
    if (["1", "true", "yes"].includes((process.env.ACTION1_READ_ONLY ?? "").toLowerCase())) {
      (config.guardrails ??= {}).readOnly = true;
    }
    return new Action1Client(config);
  }

  get baseUrl() {
    return String(this.api.baseUrl).replace(/\/$/, "");
  }

  get orgId() {
    const org = this.defaults.orgId ?? "";
    if (!org || org.startsWith("PASTE")) {
      throw new Action1Error(
        "No default orgId configured. Set defaults.orgId in config.json or ACTION1_ORG_ID."
      );
    }
    return String(org);
  }

  async token(force = false) {
    if (!force && process.env.ACTION1_ACCESS_TOKEN) return process.env.ACTION1_ACCESS_TOKEN;
    if (!force && this.tokenValue && Date.now() / 1000 < this.tokenExpiry - 120) {
      return this.tokenValue;
    }
    const { clientId, clientSecret } = this.auth;
    if (!clientId || !clientSecret || String(clientId).startsWith("PASTE")) {
      throw new Action1Error(
        "Action1 API credentials are missing. Set auth.clientId/auth.clientSecret in " +
          "config.json or ACTION1_CLIENT_ID/ACTION1_CLIENT_SECRET. Create them in the " +
          "Action1 console under Settings -> API Credentials."
      );
    }
    const response = await fetch(this.auth.tokenUrl ?? `${this.baseUrl}/oauth2/token`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded", Accept: "application/json" },
      body: new URLSearchParams({
        grant_type: "client_credentials",
        client_id: clientId,
        client_secret: clientSecret,
      }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok || !payload.access_token) {
      throw new Action1Error(`OAuth failed (HTTP ${response.status})`, {
        status: response.status,
        body: payload,
      });
    }
    this.tokenValue = payload.access_token;
    this.tokenExpiry = Date.now() / 1000 + Number(payload.expires_in ?? 3600);
    return this.tokenValue;
  }

  #checkGuardrails(method, path) {
    if (this.guardrails.readOnly && WRITE_METHODS.has(method)) {
      throw new Action1Error(`Refused ${method} ${path}: guardrails.readOnly is true.`);
    }
    for (const blocked of this.guardrails.blockedPaths ?? []) {
      if (path.startsWith(blocked)) {
        throw new Action1Error(`Refused ${method} ${path}: blocked by config guardrails.`);
      }
    }
    const allowed = (this.guardrails.allowedOrgIds ?? []).map(String);
    if (allowed.length && this.defaults.orgId && !allowed.includes(String(this.defaults.orgId))) {
      throw new Action1Error(
        `Refused ${method} ${path}: org ${this.defaults.orgId} not in guardrails.allowedOrgIds.`
      );
    }
  }

  async request(method, path, { params = {}, body = null } = {}) {
    const verb = String(method).toUpperCase();
    const cleanPath = path.startsWith("/") ? path : `/${path}`;
    this.#checkGuardrails(verb, cleanPath);

    const url = new URL(this.baseUrl + cleanPath);
    for (const [key, value] of Object.entries(params)) {
      if (value === undefined || value === null || value === "") continue;
      if (Array.isArray(value)) value.forEach((item) => url.searchParams.append(key, item));
      else url.searchParams.append(key, String(value));
    }

    const retries = Number(this.api.maxRetries ?? 3);
    for (let attempt = 0; ; attempt += 1) {
      const headers = {
        Authorization: `Bearer ${await this.token(attempt > 0)}`,
        Accept: "application/json",
        "User-Agent": this.api.userAgent ?? "action1-agent-skills/1.0",
      };
      if (body !== null) headers["Content-Type"] = "application/json";

      const response = await fetch(url, {
        method: verb,
        headers,
        body: body === null ? undefined : JSON.stringify(body),
      });
      if (response.ok) {
        const text = await response.text();
        if (!text) return {};
        const type = response.headers.get("content-type") ?? "";
        return type.includes("json") ? JSON.parse(text) : text;
      }
      const text = await response.text();
      if (response.status === 429 || response.status >= 500) {
        if (attempt < retries) {
          await new Promise((r) => setTimeout(r, Math.min(2 ** attempt * 500, 8000)));
          continue;
        }
      }
      let parsed = null;
      try {
        parsed = text ? JSON.parse(text) : null;
      } catch {
        parsed = text;
      }
      throw new Action1Error(`HTTP ${response.status} on ${verb} ${url.pathname}: ${text.slice(0, 500)}`, {
        status: response.status,
        body: parsed,
      });
    }
  }

  get(path, params = {}) {
    return this.request("GET", path, { params });
  }
  post(path, body = null, params = {}) {
    return this.request("POST", path, { body, params });
  }
  patch(path, body = null, params = {}) {
    return this.request("PATCH", path, { body, params });
  }
  delete(path, params = {}) {
    return this.request("DELETE", path, { params });
  }

  async *paginate(path, { pageSize = this.defaults.pageSize ?? 100, maxItems = null, ...params } = {}) {
    let page = Number(this.defaults.page ?? 0);
    let seen = 0;
    for (;;) {
      const batch = rows(await this.get(path, { ...params, page, pageSize }));
      if (!batch.length) return;
      for (const row of batch) {
        yield row;
        seen += 1;
        if (maxItems && seen >= maxItems) return;
      }
      if (batch.length < pageSize) return;
      page += 1;
    }
  }
}

function deepMerge(base, override) {
  if (!override) return base;
  const out = { ...base };
  for (const [key, value] of Object.entries(override)) {
    out[key] =
      value && typeof value === "object" && !Array.isArray(value) && typeof out[key] === "object"
        ? deepMerge(out[key] ?? {}, value)
        : value;
  }
  return out;
}
