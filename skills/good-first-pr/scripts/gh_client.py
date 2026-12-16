"""Small GitHub API client for good-first-pr. Standard library only.

- Auth: GITHUB_TOKEN / GH_TOKEN env var, else `gh auth token`, else unauthenticated.
  The token is kept in memory, sent only to api.github.com, and never printed or written.
- Disk cache (per run directory) so re-runs and parallel agents don't refetch.
- Rate limits: spaces out search calls, sleeps on primary/secondary limits, retries 5xx and dropped connections.
- Read-only: only GET requests, plus POST to /graphql for queries. Never mutates anything.
"""
import hashlib
import http.client
import json
import os
import re
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.github.com"
UA = "good-first-pr (read-only open-source issue finder)"


class RateLimited(Exception):
    pass


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def drop_null_nodes(x):
    """GitHub returns null entries in lists it could only partly resolve (deleted users, partial timeouts)."""
    if isinstance(x, list):
        return [drop_null_nodes(v) for v in x if v is not None]
    if isinstance(x, dict):
        return {k: drop_null_nodes(v) for k, v in x.items()}
    return x


def public_only(q):
    """A logged-in search also returns the user's private repos. This skill reads public data only, so every search says so."""
    return q if re.search(r"(?<!\S)is:public(?!\S)", q) else (q + " is:public").strip()


class GitHub:
    def __init__(self, cache_dir=None, token=None, max_age_hours=12, verbose=False):
        self.token = token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or self._gh_token()
        self.cache_dir = cache_dir
        if cache_dir:
            os.makedirs(cache_dir, exist_ok=True)
        self.max_age = max_age_hours * 3600
        self.verbose = verbose
        self.lock = threading.Lock()
        self.calls = {"rest": 0, "search": 0, "graphql": 0, "other": 0, "cache_hits": 0}
        self.core_remaining = None
        # 30/min authed, 10/min anonymous on paper; GitHub's secondary limit for search is stricter in practice
        self.search_interval = 3.5 if self.token else 7.0

    # ---------- TLS ----------
    _ssl_ctx = None  # None = Python's default context
    _ca_tried = False

    def _switch_ca_bundle(self):
        """Some Windows/Python installs lack newer root CAs (e.g. Sectigo E46, used by GitHub since 2026).
        Fall back to certifi's bundle, or pip's vendored copy, which ship with almost every Python."""
        if self._ca_tried:
            return False
        GitHub._ca_tried = True
        for mod in ("certifi", "pip._vendor.certifi"):
            try:
                m = __import__(mod, fromlist=["where"])
                GitHub._ssl_ctx = ssl.create_default_context(cafile=m.where())
                log("  TLS: system store could not verify the certificate; using the %s CA bundle instead" % mod)
                return True
            except Exception:
                continue
        log("  TLS: certificate verification failed and no certifi bundle was found. Run `pip install certifi` and retry.")
        return False

    # ---------- auth ----------
    @staticmethod
    def _gh_token():
        try:
            out = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=20)
            tok = (out.stdout or "").strip()
            return tok or None
        except Exception:
            return None

    @property
    def authed(self):
        return bool(self.token)

    # ---------- cache ----------
    def _ckey(self, *parts):
        return hashlib.sha1("\x1f".join(parts).encode("utf-8")).hexdigest()

    def _cache_get(self, key, max_age=None):
        if not self.cache_dir:
            return None
        p = os.path.join(self.cache_dir, key[:2], key + ".json")
        try:
            if time.time() - os.path.getmtime(p) > (self.max_age if max_age is None else min(max_age, self.max_age)):
                return None
            with open(p, encoding="utf-8") as f:
                self.calls["cache_hits"] += 1
                return json.load(f)
        except (OSError, ValueError):
            return None

    def _cache_put(self, key, url, data):
        if not self.cache_dir:
            return
        d = os.path.join(self.cache_dir, key[:2])
        os.makedirs(d, exist_ok=True)
        tmp = os.path.join(d, key + ".tmp%d" % threading.get_ident())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"url": url, "data": data}, f)
        os.replace(tmp, os.path.join(d, key + ".json"))

    # ---------- low level ----------
    def _note(self, headers):
        try:
            if headers and headers.get("X-RateLimit-Resource") == "core":
                self.core_remaining = int(headers.get("X-RateLimit-Remaining"))
        except (TypeError, ValueError):
            pass

    @staticmethod
    def _wait_time(headers, payload):
        ra = headers.get("Retry-After") if headers else None
        if ra:
            try:
                return int(ra) + 1
            except ValueError:
                pass
        if headers and headers.get("X-RateLimit-Remaining") == "0" and headers.get("X-RateLimit-Reset"):
            return max(1, int(headers["X-RateLimit-Reset"]) - int(time.time()) + 2)
        return 61  # secondary rate limit without a hint

    def _request(self, method, url, body=None, accept="application/vnd.github+json", raw=False, max_wait=900):
        headers = {"Accept": accept, "User-Agent": UA}
        is_github = url.startswith(API)
        if is_github:
            headers["X-GitHub-Api-Version"] = "2022-11-28"
            if self.token:
                headers["Authorization"] = "Bearer " + self.token
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        last_err = None
        for attempt in range(7):
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=45, context=self._ssl_ctx) as r:
                    self._note(r.headers)
                    txt = r.read().decode("utf-8", "replace")
                    if raw:
                        return txt
                    return json.loads(txt) if txt else None
            except urllib.error.HTTPError as e:
                payload = ""
                try:
                    payload = e.read().decode("utf-8", "replace")
                except Exception:
                    pass
                self._note(e.headers)
                low = payload.lower()
                if e.code in (403, 429) and ("rate limit" in low or (e.headers and (e.headers.get("Retry-After") or e.headers.get("X-RateLimit-Remaining") == "0"))):
                    wait = self._wait_time(e.headers, payload)
                    if "secondary" in low and "/search/" in url:
                        # back off the search pace for the rest of the run
                        self.search_interval = min(20.0, self.search_interval * 2)
                    if wait > max_wait:
                        raise RateLimited("rate limit; resets in %ds (%s)" % (wait, url))
                    log("  rate limited, sleeping %ds ..." % wait)
                    time.sleep(wait)
                    continue
                if e.code in (404, 406, 410, 451, 409):
                    return None  # missing / gone / blocked / empty repo
                if e.code in (500, 502, 503, 504):
                    last_err = e
                    time.sleep(2 * (attempt + 1))
                    continue
                if e.code == 422:
                    log("  422 for", url[:160], payload[:200])
                    return None
                raise
            except (OSError, http.client.HTTPException) as e:  # no connection, a timeout, or cut off halfway through an answer
                last_err = e
                if "CERTIFICATE_VERIFY_FAILED" in str(e) and self._switch_ca_bundle():
                    continue
                time.sleep(2 * (attempt + 1))
                continue
        raise RuntimeError("giving up on %s: %s" % (url[:160], last_err))

    # ---------- public API ----------
    def get(self, path, params=None, accept="application/vnd.github+json", raw=False, use_cache=True):
        url = path if path.startswith("http") else API + path
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        if not url.startswith(API) and accept == "application/vnd.github+json":
            accept = "application/json"
        key = self._ckey("GET", accept, url)
        if use_cache:
            hit = self._cache_get(key)
            if hit is not None:
                return hit.get("data")
        if url.startswith(API + "/search/"):
            self._throttle_search()
            self.calls["search"] += 1
        elif url.startswith(API):
            self.calls["rest"] += 1
        else:
            self.calls["other"] += 1
        if self.verbose:
            log("GET", url[:180])
        data = self._request("GET", url, accept=accept, raw=raw)
        if use_cache:
            self._cache_put(key, url, data)
        return data

    def get_raw_file(self, owner, repo, path):
        """Text of a file in the default branch, or None."""
        return self.get("/repos/%s/%s/contents/%s" % (owner, repo, urllib.parse.quote(path)),
                        accept="application/vnd.github.raw", raw=True)

    def pages(self, path, params=None, max_pages=3, per_page=100):
        params = dict(params or {})
        params["per_page"] = per_page
        out = []
        for page in range(1, max_pages + 1):
            params["page"] = page
            chunk = self.get(path, params)
            if not chunk:
                break
            if isinstance(chunk, dict) and "items" in chunk:
                chunk = chunk["items"]
            out.extend(chunk)
            if len(chunk) < per_page:
                break
        return out

    def search_issues(self, q, sort=None, order="desc", per_page=50, max_pages=1):
        params = {"q": public_only(q), "per_page": per_page}
        if sort:
            params["sort"] = sort
            params["order"] = order
        out = []
        for page in range(1, max_pages + 1):
            params["page"] = page
            res = self.get("/search/issues", params)
            items = (res or {}).get("items") or []
            out.extend(items)
            if len(items) < per_page:
                break
        return out

    def search_repos(self, q, sort=None, per_page=50, max_pages=1):
        params = {"q": public_only(q), "per_page": per_page}
        if sort:
            params["sort"] = sort
            params["order"] = "desc"
        out = []
        for page in range(1, max_pages + 1):
            params["page"] = page
            res = self.get("/search/repositories", params)
            items = (res or {}).get("items") or []
            out.extend(items)
            if len(items) < per_page:
                break
        return out

    def graphql(self, query, variables=None, use_cache=True, max_age_hours=None):
        """Returns `data` or None when unauthenticated (GraphQL needs a token). `max_age_hours` shortens the cache for data that goes stale fast."""
        if not self.token:
            return None
        variables = variables or {}
        key = self._ckey("GQL", query, json.dumps(variables, sort_keys=True))
        if use_cache:
            hit = self._cache_get(key, None if max_age_hours is None else max_age_hours * 3600)
            if hit is not None:
                return drop_null_nodes(hit.get("data"))
        for attempt in range(4):
            self.calls["graphql"] += 1
            res = self._request("POST", API + "/graphql", body={"query": query, "variables": variables})
            errs = (res or {}).get("errors") or []
            if any((e.get("type") == "RATE_LIMITED") for e in errs):
                log("  GraphQL rate limited, sleeping 60s ...")
                time.sleep(61)
                continue
            data = (res or {}).get("data")
            if errs and not data:
                if attempt < 2 and "went wrong" in json.dumps(errs):  # transient server-side timeout
                    time.sleep(3 * (attempt + 1))
                    continue
                log("  GraphQL error:", json.dumps(errs)[:300])
                return None
            if use_cache:
                self._cache_put(key, "graphql", data)
            return drop_null_nodes(data)
        return None

    def fetch_json(self, url):
        """Non-GitHub public JSON (npm, PyPI, crates.io, GSoC). No auth header is ever sent."""
        return self.get(url)

    # ---------- helpers ----------
    def _throttle_search(self):
        """Space search calls across threads and across processes sharing the cache dir."""
        with self.lock:
            stamp = os.path.join(self.cache_dir, ".search_stamp") if self.cache_dir else None
            last = 0.0
            if stamp and os.path.exists(stamp):
                try:
                    last = os.path.getmtime(stamp)
                except OSError:
                    pass
            last = max(last, getattr(self, "_last_search", 0.0))
            wait = last + self.search_interval - time.time()
            if wait > 0:
                time.sleep(wait)
            self._last_search = time.time()
            if stamp:
                with open(stamp, "w") as f:
                    f.write(str(self._last_search))

    def rate_status(self):
        res = self._request("GET", API + "/rate_limit")
        r = (res or {}).get("resources", {})
        return {k: {"remaining": v.get("remaining"), "limit": v.get("limit"),
                    "resets_in_s": max(0, v.get("reset", 0) - int(time.time()))}
                for k, v in r.items() if k in ("core", "search", "graphql")}
