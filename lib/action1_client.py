#!/usr/bin/env python3
"""Action1 API client shared by every skill in this repository.

Design rules (keep these intact — the skills depend on them):

1. All configuration comes from ONE file: ``config.json`` at the repo root.
   ``config.local.json`` (git-ignored) may override it, and environment
   variables override both.
2. Standard library only. No pip installs, no SDK version drift.
3. Every write path is gated by ``guardrails`` in the config.
4. List responses are never assumed to have a specific envelope — ``rows()``
   finds the first array of objects wherever the API put it.

Environment overrides
---------------------
ACTION1_CONFIG              path to an alternative config file
ACTION1_BASE_URL            overrides api.baseUrl (and derives tokenUrl)
ACTION1_CLIENT_ID           overrides auth.clientId
ACTION1_CLIENT_SECRET       overrides auth.clientSecret
ACTION1_ORG_ID              overrides defaults.orgId
ACTION1_ACCESS_TOKEN        use this bearer token verbatim, skip the token call
ACTION1_READ_ONLY=1         force guardrails.readOnly
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Iterable, Iterator, Mapping, Sequence

REGIONS = {
    "na-2": "https://app.na-2.action1.com",
    "na": "https://app.action1.com",
    "eu": "https://app.eu.action1.com",
    "uk": "https://app.uk.action1.com",
    "au": "https://app.au.action1.com",
}

API_VERSION = "3.0"
WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Action1Error(RuntimeError):
    """Raised for transport failures, non-2xx responses, and guardrail blocks."""

    def __init__(self, message: str, status: int | None = None, body: Any = None):
        super().__init__(message)
        self.status = status
        self.body = body


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
def _deep_merge(base: dict, override: Mapping[str, Any]) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(out.get(key), Mapping):
            out[key] = _deep_merge(dict(out[key]), value)
        else:
            out[key] = value
    return out


def load_config(path: str | os.PathLike[str] | None = None) -> dict:
    """Load config.json, then overlay config.local.json and env vars."""
    path = path or os.environ.get("ACTION1_CONFIG") or os.path.join(REPO_ROOT, "config.json")
    with open(path, "r", encoding="utf-8") as handle:
        config = json.load(handle)

    local = os.path.splitext(str(path))[0] + ".local.json"
    if os.path.exists(local):
        with open(local, "r", encoding="utf-8") as handle:
            config = _deep_merge(config, json.load(handle))

    api = config.setdefault("api", {})
    auth = config.setdefault("auth", {})
    defaults = config.setdefault("defaults", {})

    base_url = os.environ.get("ACTION1_BASE_URL")
    if not base_url:
        region = api.get("region", "na-2")
        current = str(api.get("baseUrl", ""))
        if current.startswith("PASTE") or not current:
            base_url = f"{REGIONS[region]}/api/{API_VERSION}"
    if base_url:
        api["baseUrl"] = base_url.rstrip("/")
        token_url = str(auth.get("tokenUrl") or "")
        api_host = urllib.parse.urlsplit(api["baseUrl"]).netloc
        token_host = urllib.parse.urlsplit(token_url).netloc
        if not token_url or token_host != api_host or os.environ.get("ACTION1_BASE_URL"):
            # A token minted on one Action1 region is rejected by another, so the
            # token endpoint always follows the configured base URL.
            auth["tokenUrl"] = f"{api['baseUrl']}/oauth2/token"

    for env_key, section, key in (
        ("ACTION1_CLIENT_ID", auth, "clientId"),
        ("ACTION1_CLIENT_SECRET", auth, "clientSecret"),
        ("ACTION1_ORG_ID", defaults, "orgId"),
    ):
        if os.environ.get(env_key):
            section[key] = os.environ[env_key]

    if os.environ.get("ACTION1_READ_ONLY", "").lower() in {"1", "true", "yes"}:
        config.setdefault("guardrails", {})["readOnly"] = True

    api.setdefault("timeoutMs", 30000)
    api.setdefault("maxRetries", 3)
    api.setdefault("userAgent", "action1-agent-skills/1.0")
    defaults.setdefault("page", 0)
    defaults.setdefault("pageSize", 100)
    return config


def _scrub(text: str, config: Mapping[str, Any]) -> str:
    """Never let a client secret or bearer token reach a log line."""
    secret = str(config.get("auth", {}).get("clientSecret") or "")
    if secret and secret not in {"", "PASTE_ACTION1_CLIENT_SECRET"}:
        text = text.replace(secret, "***REDACTED***")
    token = os.environ.get("ACTION1_ACCESS_TOKEN")
    if token:
        text = text.replace(token, "***REDACTED***")
    return text


# --------------------------------------------------------------------------- #
# Client
# --------------------------------------------------------------------------- #
class Action1Client:
    """Thin, deterministic wrapper over the Action1 REST API."""

    def __init__(self, config: Mapping[str, Any] | None = None):
        self.config = dict(config or load_config())
        self.api = self.config["api"]
        self.auth = self.config.get("auth", {})
        self.defaults = self.config.get("defaults", {})
        self.guardrails = self.config.get("guardrails", {})
        self._token: str | None = None
        self._token_expiry: float = 0.0

    # -- auth ---------------------------------------------------------------
    @property
    def base_url(self) -> str:
        return str(self.api["baseUrl"]).rstrip("/")

    def _cache_path(self) -> str:
        cached = self.auth.get("tokenCachePath") or ".cache/action1-token.json"
        return cached if os.path.isabs(cached) else os.path.join(REPO_ROOT, cached)

    def _read_cache(self) -> tuple[str, float] | None:
        try:
            with open(self._cache_path(), "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if data.get("baseUrl") != self.base_url:
                return None  # token is region-specific; never reuse across servers
            return str(data["accessToken"]), float(data["expiresAt"])
        except (OSError, KeyError, ValueError, TypeError):
            return None

    def _write_cache(self, token: str, expires_at: float) -> None:
        path = self._cache_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(
                    {"accessToken": token, "expiresAt": expires_at, "baseUrl": self.base_url},
                    handle,
                )
            os.chmod(path, 0o600)
        except OSError:
            pass  # cache is an optimisation; never fail a call because of it

    def token(self, force: bool = False) -> str:
        """Return a bearer token, reusing the cache until ``tokenSkewSeconds``."""
        env_token = os.environ.get("ACTION1_ACCESS_TOKEN")
        if env_token and not force:
            return env_token
        skew = int(self.auth.get("tokenSkewSeconds", 120))
        if not force and self._token and time.time() < self._token_expiry - skew:
            return self._token
        if not force:
            cached = self._read_cache()
            if cached and time.time() < cached[1] - skew:
                self._token, self._token_expiry = cached
                return self._token

        client_id = str(self.auth.get("clientId") or "")
        client_secret = str(self.auth.get("clientSecret") or "")
        if not client_id or not client_secret or client_id.startswith("PASTE_"):
            raise Action1Error(
                "Action1 API credentials are not configured. Set auth.clientId and "
                "auth.clientSecret in config.json (or ACTION1_CLIENT_ID / "
                "ACTION1_CLIENT_SECRET). Create credentials in the Action1 console "
                "under Settings -> API Credentials."
            )

        form = urllib.parse.urlencode(
            {
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
            }
        ).encode()
        token_url = str(self.auth.get("tokenUrl") or f"{self.base_url}/oauth2/token")
        payload = self._http(
            "POST",
            token_url,
            body=form,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            absolute=True,
        )
        access = payload.get("access_token")
        if not access:
            raise Action1Error("OAuth token response contained no access_token", body=payload)
        expires_in = int(payload.get("expires_in", 3600) or 3600)
        self._token = str(access)
        self._token_expiry = time.time() + expires_in
        self._write_cache(self._token, self._token_expiry)
        return self._token

    # -- guardrails ---------------------------------------------------------
    def _check_guardrails(self, method: str, path: str, params: Mapping[str, Any] | None) -> None:
        if self.guardrails.get("readOnly") and method in WRITE_METHODS:
            raise Action1Error(
                f"Refused {method} {path}: guardrails.readOnly is true "
                "(set ACTION1_READ_ONLY=0 or edit config.json to allow writes)."
            )
        for blocked in self.guardrails.get("blockedPaths", []) or []:
            if path.startswith(blocked):
                raise Action1Error(f"Refused {method} {path}: path is blocked by config guardrails.")
        allowed = [str(x) for x in (self.guardrails.get("allowedOrgIds") or [])]
        if allowed:
            org = (params or {}).get("orgId") or self.defaults.get("orgId")
            segments = [seg for seg in path.split("/") if seg]
            org_like = org or next(
                (seg for seg in segments if sum(ch.isdigit() for ch in seg) >= 4), None
            )
            if org_like and str(org_like) not in allowed:
                raise Action1Error(
                    f"Refused {method} {path}: org {org_like} is not in guardrails.allowedOrgIds."
                )

    # -- transport ----------------------------------------------------------
    def _http(
        self,
        method: str,
        url: str,
        *,
        body: Any = None,
        headers: Mapping[str, str] | None = None,
        absolute: bool = False,
    ) -> Any:
        timeout = int(self.api.get("timeoutMs", 30000)) / 1000.0
        retries = int(self.api.get("maxRetries", 3))
        request_headers = {
            "User-Agent": str(self.api.get("userAgent", "action1-agent-skills/1.0")),
            "Accept": "application/json",
        }
        if not absolute:
            request_headers["Authorization"] = f"Bearer {self.token()}"
        elif self._token and "Authorization" not in (headers or {}):
            request_headers["Authorization"] = f"Bearer {self._token}"
        request_headers.update(headers or {})

        data = None
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            request_headers.setdefault("Content-Type", "application/json")

        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                request = urllib.request.Request(
                    url, data=data, headers=request_headers, method=method
                )
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    raw = response.read()
                    if not raw:
                        return {}
                    content_type = response.headers.get("Content-Type", "")
                    if "json" in content_type:
                        return json.loads(raw.decode("utf-8"))
                    return raw.decode("utf-8", errors="replace")
            except urllib.error.HTTPError as error:
                raw = error.read().decode("utf-8", errors="replace")
                try:
                    parsed = json.loads(raw) if raw else None
                except ValueError:
                    parsed = raw
                if error.code == 401 and not absolute and attempt == 0:
                    self.token(force=True)  # expired/revoked token: refresh once
                    request_headers["Authorization"] = f"Bearer {self.token()}"
                    continue
                if error.code in {429, 500, 502, 503, 504} and attempt < retries:
                    time.sleep(min(2 ** attempt, 8))
                    last_error = Action1Error(raw, error.code, parsed)
                    continue
                raise Action1Error(
                    _scrub(f"HTTP {error.code} on {method} {url}: {raw[:500]}", self.config),
                    error.code,
                    parsed,
                ) from None
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                if attempt < retries:
                    time.sleep(min(2 ** attempt, 8))
                    last_error = Action1Error(f"Transport error: {error}")
                    continue
                raise Action1Error(f"Transport error on {method} {url}: {error}") from None
        raise last_error or Action1Error(f"Request failed: {method} {url}")

    # -- public API ---------------------------------------------------------
    def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        body: Any = None,
    ) -> Any:
        """Call an API path such as ``/endpoints/managed/{orgId}``."""
        method = method.upper()
        path = "/" + path.lstrip("/")
        self._check_guardrails(method, path, params)
        url = f"{self.base_url}{path}"
        if params:
            clean = {k: v for k, v in params.items() if v is not None and v != ""}
            if clean:
                url = f"{url}?{urllib.parse.urlencode(clean, doseq=True)}"
        try:
            return self._http(method, url, body=body)
        except Action1Error as error:
            error.args = (_scrub(str(error), self.config),)
            raise

    def get(self, path: str, **params: Any) -> Any:
        return self.request("GET", path, params=params)

    def post(self, path: str, body: Any = None, **params: Any) -> Any:
        return self.request("POST", path, body=body, params=params)

    def patch(self, path: str, body: Any = None, **params: Any) -> Any:
        return self.request("PATCH", path, body=body, params=params)

    def delete(self, path: str, **params: Any) -> Any:
        return self.request("DELETE", path, params=params)

    # -- convenience --------------------------------------------------------
    @property
    def org_id(self) -> str:
        org = str(self.defaults.get("orgId") or "")
        if not org or org.startswith("PASTE_"):
            raise Action1Error(
                "No default orgId configured. Set defaults.orgId in config.json, or run "
                "`python scripts/action1.py orgs` and pick one."
            )
        return org

    def organizations(self) -> list[dict]:
        payload = self.get("/organizations")
        return [row for row in rows(payload) if isinstance(row, dict)]

    def resolve_org(self, org: str | None = None) -> str:
        """Accept an org id, an org name, or nothing (config default)."""
        if not org:
            return self.org_id
        if org.startswith("PASTE_"):
            return self.org_id
        for candidate in self.organizations():
            if str(candidate.get("name", "")).lower() == org.lower():
                return str(candidate.get("id"))
        return org

    def paginate(
        self,
        path: str,
        *,
        page_size: int | None = None,
        max_items: int | None = None,
        **params: Any,
    ) -> Iterator[dict]:
        """Walk paged list endpoints until a short page comes back."""
        size = int(page_size or self.defaults.get("pageSize", 100))
        page = int(params.pop("page", self.defaults.get("page", 0)))
        seen = 0
        while True:
            payload = self.get(path, page=page, pageSize=size, **params)
            batch = rows(payload)
            if not batch:
                return
            for row in batch:
                yield row
                seen += 1
                if max_items and seen >= max_items:
                    return
            if len(batch) < size:
                return
            page += 1

    def search(self, query: str, org: str | None = None) -> Any:
        return self.get(f"/search/{self.resolve_org(org)}", q=query)


# --------------------------------------------------------------------------- #
# Response helpers
# --------------------------------------------------------------------------- #
def rows(payload: Any) -> list:
    """Return the list of records from any Action1 list response.

    Action1 wraps collections in an object (``items`` / ``content`` / ``data`` /
    ``rows`` / ``records`` depending on the endpoint), and a few endpoints return
    a bare array. Rather than guessing, take the first array of objects found.
    """
    if payload is None:
        return []
    if isinstance(payload, list):
        return payload
    if isinstance(payload, str):
        return []
    if isinstance(payload, Mapping):
        for key in ("items", "content", "data", "rows", "records", "results", "value", "list"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, Mapping):
                nested = rows(value)
                if nested:
                    return nested
        for value in payload.values():
            if isinstance(value, list) and value and isinstance(value[0], Mapping):
                return value
    return []


def total(payload: Any) -> int | None:
    """Best-effort total-record count for a paged response."""
    if isinstance(payload, Mapping):
        for key in ("total", "totalCount", "totalItems", "count"):
            if isinstance(payload.get(key), int):
                return payload[key]
        for value in payload.values():
            if isinstance(value, Mapping):
                found = total(value)
                if found is not None:
                    return found
    return None


def pick(row: Any, *keys: str, default: Any = None) -> Any:
    """Read the first present key — useful for case/spelling drift across endpoints."""
    if not isinstance(row, Mapping):
        return default
    for key in keys:
        if key in row and row[key] is not None:
            return row[key]
    lowered = {str(k).lower(): v for k, v in row.items()}
    for key in keys:
        if key.lower() in lowered:
            return lowered[key.lower()]
    return default


def chunked(sequence: Sequence[Any], size: int) -> Iterable[Sequence[Any]]:
    for start in range(0, len(sequence), size):
        yield sequence[start : start + size]


if __name__ == "__main__":  # smoke test: `python lib/action1_client.py`
    client = Action1Client()
    print("baseUrl :", client.base_url)
    print("orgId   :", client.defaults.get("orgId"))
    print("token   :", f"{client.token()[:12]}… (len {len(client.token())})")
    orgs = client.organizations()
    print("orgs    :", [(pick(o, "id"), pick(o, "name")) for o in orgs][:10])
