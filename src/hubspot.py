"""Small HubSpot CRM API client: throttling, retries, batch upsert, associations.

HubSpot private apps on free/starter portals allow ~100 requests per 10 seconds
(search: ~5 per second). We stay under that with a fixed minimum gap between
calls and back off on 429/5xx, honoring Retry-After.
"""
from __future__ import annotations

import time

import requests

BASE = "https://api.hubapi.com"
BATCH = 100              # max records per batch upsert/read
ASSOC_BATCH = 500
MIN_INTERVAL = 0.12      # seconds between calls, ~8 req/s
SEARCH_INTERVAL = 0.25   # search endpoints are limited separately
MAX_RETRIES = 6

PROPERTY_GROUPS = {"companies": "companyinformation", "contacts": "contactinformation",
                   "deals": "dealinformation", "tickets": "ticketinformation"}


class HubSpotError(RuntimeError):
    pass


class HubSpot:
    def __init__(self, token: str):
        self._session = requests.Session()
        self._session.headers.update({"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        self._last_call = 0.0
        self.calls = 0

    # ------------------------------------------------------------------ core
    def request(self, method: str, path: str, *, json=None, params=None, search: bool = False) -> dict:
        for attempt in range(MAX_RETRIES):
            wait = (SEARCH_INTERVAL if search else MIN_INTERVAL) - (time.monotonic() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()
            self.calls += 1
            try:
                r = self._session.request(method, BASE + path, json=json, params=params, timeout=60)
            except requests.RequestException as e:
                if attempt == MAX_RETRIES - 1:
                    raise HubSpotError(f"{method} {path}: network error {type(e).__name__}") from None
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                delay = float(r.headers.get("Retry-After", 0)) or min(2 ** attempt, 30)
                print(f"    HubSpot {r.status_code} on {path}; retrying in {delay:.0f}s")
                time.sleep(delay)
                continue
            if r.status_code == 401:
                raise HubSpotError("HubSpot rejected the token (401). Check HUBSPOT_TOKEN in .env.")
            if r.status_code == 403:
                raise HubSpotError(f"HubSpot token lacks a scope for {method} {path} (403): {r.text[:300]}")
            if r.status_code >= 400:
                raise HubSpotError(f"{method} {path} -> {r.status_code}: {r.text[:500]}")
            return r.json() if r.content else {}
        raise HubSpotError(f"{method} {path}: gave up after {MAX_RETRIES} retries")

    # ------------------------------------------------------------ properties
    def ensure_property(self, obj: str, name: str, label: str, *, type_: str = "string",
                        field_type: str = "text", unique: bool = False) -> bool:
        """Create a custom property if missing. Returns False if HubSpot refuses (e.g. plan limit)."""
        try:
            self.request("GET", f"/crm/v3/properties/{obj}/{name}")
            return True
        except HubSpotError as e:
            if "404" not in str(e):
                raise
        body = {"name": name, "label": label, "type": type_, "fieldType": field_type,
                "groupName": PROPERTY_GROUPS[obj], "hasUniqueValue": unique}
        try:
            self.request("POST", f"/crm/v3/properties/{obj}", json=body)
            return True
        except HubSpotError as e:
            if unique:
                raise
            print(f"    Could not create optional property {obj}.{name}; its value goes in the description instead "
                  f"({str(e)[:120]})")
            return False

    def property_options(self, obj: str, name: str) -> set[str]:
        prop = self.request("GET", f"/crm/v3/properties/{obj}/{name}")
        return {o["value"] for o in prop.get("options", [])}

    def pipeline(self, obj: str) -> dict:
        pipelines = self.request("GET", f"/crm/v3/pipelines/{obj}")["results"]
        return next((p for p in pipelines if p["id"] in ("default", "0")), pipelines[0])

    # ---------------------------------------------------------------- upsert
    def batch_upsert(self, obj: str, records: list[tuple[str, dict]]) -> dict[str, str]:
        """Upsert (supabase_id, properties) pairs keyed on the unique supabase_id property.
        Returns {supabase_id: hubspot_id}."""
        ids: dict[str, str] = {}
        failed = 0
        for k in range(0, len(records), BATCH):
            chunk = records[k:k + BATCH]
            inputs = [{"idProperty": "supabase_id", "id": sid, "properties": {**props, "supabase_id": sid}}
                      for sid, props in chunk]
            resp = self.request("POST", f"/crm/v3/objects/{obj}/batch/upsert", json={"inputs": inputs})
            for res in resp.get("results", []):
                sid = res.get("properties", {}).get("supabase_id")
                if sid:
                    ids[sid] = res["id"]
            for err in resp.get("errors", []):
                failed += 1
                print(f"    {obj} upsert error: {err.get('message', err)[:200]}")
            print(f"    {obj}: {min(k + BATCH, len(records))}/{len(records)}", end="\r")
        print()
        missing = [sid for sid, _ in records if sid not in ids]
        if missing:  # older API versions omit properties in the response: look the IDs up
            ids.update(self.batch_read_ids(obj, missing))
        if failed:
            print(f"    {failed} {obj} records failed")
        return ids

    def batch_read_ids(self, obj: str, sids: list[str]) -> dict[str, str]:
        ids = {}
        for k in range(0, len(sids), BATCH):
            body = {"idProperty": "supabase_id", "properties": ["supabase_id"],
                    "inputs": [{"id": s} for s in sids[k:k + BATCH]]}
            for res in self.request("POST", f"/crm/v3/objects/{obj}/batch/read", json=body).get("results", []):
                ids[res["properties"]["supabase_id"]] = res["id"]
        return ids

    # ---------------------------------------------------------- associations
    def associate(self, from_obj: str, to_obj: str, pairs: list[tuple[str, str]]) -> int:
        """Create default associations between HubSpot IDs. Idempotent."""
        done = 0
        for k in range(0, len(pairs), ASSOC_BATCH):
            chunk = pairs[k:k + ASSOC_BATCH]
            body = {"inputs": [{"from": {"id": f}, "to": {"id": t}} for f, t in chunk]}
            resp = self.request("POST", f"/crm/v4/associations/{from_obj}/{to_obj}/batch/associate/default", json=body)
            done += len(chunk) - len(resp.get("errors", []))
        return done

    # ------------------------------------------------------- hygiene bot
    def list_all(self, obj: str, props: list[str], associations: tuple[str, ...] = ()) -> list[dict]:
        """Every record of an object type (paged list endpoint, not search)."""
        out, after = [], None
        params = {"limit": 100, "properties": ",".join(props), "archived": "false"}
        if associations:
            params["associations"] = ",".join(associations)
        while True:
            if after:
                params["after"] = after
            resp = self.request("GET", f"/crm/v3/objects/{obj}", params=params)
            out.extend(resp.get("results", []))
            after = resp.get("paging", {}).get("next", {}).get("after")
            if not after:
                return out

    def batch_update(self, obj: str, updates: list[tuple[str, dict]]) -> int:
        """Update properties by HubSpot id. Returns how many records HubSpot confirmed."""
        done = 0
        for k in range(0, len(updates), BATCH):
            inputs = [{"id": i, "properties": p} for i, p in updates[k:k + BATCH]]
            resp = self.request("POST", f"/crm/v3/objects/{obj}/batch/update", json={"inputs": inputs})
            done += len(resp.get("results", []))
        return done

    def create_tasks(self, tasks: list[dict]) -> list[str]:
        """Create tasks (each {"properties":…, "associations":…}); ids in input order."""
        ids = []
        for t in tasks:  # one call each: batch create does not guarantee result order
            ids.append(self.request("POST", "/crm/v3/objects/tasks", json=t)["id"])
        return ids

    def read_tasks(self, ids: list[str]) -> dict[str, dict]:
        """Task properties by id. Ids HubSpot no longer has (deleted tasks) are absent."""
        out = {}
        for k in range(0, len(ids), BATCH):
            body = {"properties": ["hs_task_status", "hs_task_body", "hs_task_subject"],
                    "inputs": [{"id": i} for i in ids[k:k + BATCH]]}
            for res in self.request("POST", "/crm/v3/objects/tasks/batch/read", json=body).get("results", []):
                if not res.get("archived"):
                    out[res["id"]] = res["properties"]
        return out

    def merge_contacts(self, primary_id: str, merge_id: str) -> str:
        """Merge merge_id into primary_id. HubSpot returns the survivor under a NEW id."""
        return self.request("POST", "/crm/v3/objects/contacts/merge",
                            json={"primaryObjectId": primary_id, "objectIdToMerge": merge_id})["id"]

    def archive(self, obj: str, hs_id: str) -> None:
        self.request("DELETE", f"/crm/v3/objects/{obj}/{hs_id}")

    # ------------------------------------------------------------ validation
    def count_with_property(self, obj: str, prop: str) -> int:
        body = {"filterGroups": [{"filters": [{"propertyName": prop, "operator": "HAS_PROPERTY"}]}], "limit": 1}
        return self.request("POST", f"/crm/v3/objects/{obj}/search", json=body, search=True)["total"]

    def sample_deals_with_companies(self, n: int) -> list[tuple[str, set[str]]]:
        """[(deal supabase_id, {associated company supabase_ids})] for n deals."""
        body = {"filterGroups": [{"filters": [{"propertyName": "supabase_id", "operator": "HAS_PROPERTY"}]}],
                "properties": ["supabase_id"], "limit": n}
        deals = self.request("POST", "/crm/v3/objects/deals/search", json=body, search=True)["results"]
        out = []
        for d in deals:
            assoc = self.request("GET", f"/crm/v4/objects/deals/{d['id']}/associations/companies")["results"]
            companies = set()
            for a in assoc:
                c = self.request("GET", f"/crm/v3/objects/companies/{a['toObjectId']}",
                                 params={"properties": "supabase_id"})
                companies.add(c["properties"].get("supabase_id"))
            out.append((d["properties"]["supabase_id"], companies))
        return out
