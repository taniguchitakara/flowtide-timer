#!/usr/bin/env python3
"""Flowtide Timer helper: serves the timer page and hides or quits blocked apps during focus sessions.

Usage: helper.py PORT HOST_APP
Listens on 127.0.0.1 only. HOST_APP is the browser that shows the timer; it can never be blocked.
Blocking switches off by itself when the session's end time passes, when the page stops sending
heartbeats, or when the page is closed.
"""
import re
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from urllib.parse import urlparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 47831
HOST_APP = sys.argv[2] if len(sys.argv) > 2 else ""
HERE = os.path.dirname(os.path.abspath(__file__))
PROTECTED = {"Finder", "Dock", "loginwindow", "SystemUIServer", "System Settings",
             "System Preferences", "Flowtide Timer"}
HEARTBEAT_S = 150      # blocking stops if the page goes quiet for this long
IDLE_EXIT_S = 900      # the helper quits when nothing has contacted it for this long
CYCLE_S = 2
VALID_HOSTS = {"127.0.0.1:%d" % PORT, "localhost:%d" % PORT}
VALID_ORIGINS = {"http://127.0.0.1:%d" % PORT, "http://localhost:%d" % PORT}

STORE_DIR = os.path.expanduser("~/Library/Application Support/Flowtide Timer")
STORE_FILE = os.path.join(STORE_DIR, "store.json")
PLACEHOLDER = b"/*__FLOW_STORE__*/null"
store_lock = threading.Lock()


def read_store():
    try:
        with open(STORE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_store_key(key, value):
    """Saves one setting. The file is replaced atomically so a crash cannot corrupt it."""
    with store_lock:
        data = read_store()
        data[key] = value
        blob = json.dumps(data)
        if len(blob) > 1_000_000:
            return False
        os.makedirs(STORE_DIR, exist_ok=True)
        tmp = STORE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(blob)
        os.replace(tmp, STORE_FILE)
        return True


# ---- Notion (uses the person's own integration key, kept in a private file on this Mac) ----
NOTION_DB = "4244ed59-96a5-8189-aa93-dbc2fd52bba4"   # the "Focus Sessions" database
TOKEN_FILE = os.path.join(STORE_DIR, "notion-token")


def read_token():
    try:
        with open(TOKEN_FILE, "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def save_token(token):
    os.makedirs(STORE_DIR, exist_ok=True)
    fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(token)
    os.chmod(TOKEN_FILE, 0o600)


def notion(method, path, payload=None):
    """Calls the Notion API. Returns (http_status, json). The key is never sent back to the page."""
    token = read_token()
    if not token:
        return 401, {"error": "no_token"}
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        "https://api.notion.com/v1" + path, data=data, method=method,
        headers={"Authorization": "Bearer " + token, "Notion-Version": "2022-06-28",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read() or b"{}")
        except ValueError:
            body = {}
        return e.code, {"error": body.get("code", "http_%d" % e.code)}
    except (urllib.error.URLError, OSError, ValueError):
        return 0, {"error": "network"}


def notion_log(item):
    task = str(item.get("task") or "Focus session")[:200]
    minutes = float(item.get("minutes", 0))
    if not 0 <= minutes <= 1440:
        raise ValueError("minutes")
    ended = str(item.get("ended", ""))
    datetime.fromisoformat(ended.replace("Z", "+00:00"))   # raises ValueError when malformed
    return notion("POST", "/pages", {
        "parent": {"database_id": NOTION_DB},
        "properties": {
            "Task": {"title": [{"text": {"content": task}}]},
            "Type": {"select": {"name": "Focus"}},
            "Minutes": {"number": minutes},
            "Completed": {"checkbox": bool(item.get("completed", True))},
            "Ended": {"date": {"start": ended}},
        }})


def notion_totals():
    rows, cursor = [], None
    for _ in range(5):
        body = {"filter": {"property": "Type", "select": {"equals": "Focus"}},
                "sorts": [{"property": "Ended", "direction": "descending"}], "page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        code, res = notion("POST", "/databases/%s/query" % NOTION_DB, body)
        if code != 200:
            return code, res
        for page in res.get("results", []):
            props = page.get("properties", {})
            start = (props.get("Ended", {}).get("date") or {}).get("start")
            if start:
                rows.append({"ended": start,
                             "minutes": props.get("Minutes", {}).get("number") or 0,
                             "completed": "__YES__" if props.get("Completed", {}).get("checkbox") else "__NO__"})
        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor")
    return 200, {"rows": rows}


lock = threading.Lock()
state = {"active": False, "blocked": [], "sites": [], "mode": "hide", "until": 0.0, "seen": 0.0}
site_issue = {"text": ""}
events = []            # recent "blocked app or site opened" events for the page's characters
event_seq = [0]
event_seen = {}


def record_event(kind, name):
    now = time.time()
    if now - event_seen.get((kind, name), 0) < 10:
        return
    event_seen[(kind, name)] = now
    with lock:
        event_seq[0] += 1
        events.append({"id": event_seq[0], "kind": kind, "name": name})
        del events[:-20]
last_request = [time.time()]
last_quit = {}
_app_cache = {"at": 0.0, "names": []}


def installed_apps():
    now = time.time()
    if now - _app_cache["at"] < 30 and _app_cache["names"]:
        return _app_cache["names"]
    dirs = ["/Applications", "/Applications/Utilities", "/System/Applications",
            "/System/Applications/Utilities", os.path.expanduser("~/Applications")]
    names = set()
    for d in dirs:
        try:
            for entry in os.listdir(d):
                if entry.endswith(".app"):
                    names.add(entry[:-4])
        except OSError:
            pass
    names -= PROTECTED
    _app_cache.update(at=now, names=sorted(names, key=str.lower))
    return _app_cache["names"]


def osa(script):
    try:
        out = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=8)
        return out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def running_apps():
    out = osa('tell application "System Events" to get name of every process whose background only is false')
    return {n.strip() for n in out.split(", ")} if out else set()


def esc(name):
    return name.replace("\\", "\\\\").replace('"', '\\"')


def block(name, mode):
    if mode == "quit":
        if time.time() - last_quit.get(name, 0) < 10:   # give a "save changes?" dialog time
            return
        last_quit[name] = time.time()
        osa('tell application "%s" to quit' % esc(name))
    else:
        osa('tell application "System Events" to set visible of process "%s" to false' % esc(name))


CHROMIUM = ["Google Chrome", "Brave Browser", "Microsoft Edge", "Arc", "Chromium", "Vivaldi"]
SITE_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,98}[a-z0-9])?$")
BLOCKED_URL = "http://127.0.0.1:%d/blocked" % PORT


def osa_full(script):
    try:
        out = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=8)
        return out.returncode, out.stdout.strip(), out.stderr
    except (OSError, subprocess.SubprocessError):
        return 1, "", ""


def host_blocked(url, sites):
    """Returns the blocked domain that the URL belongs to, or an empty string."""
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    if host in ("127.0.0.1", "localhost", ""):
        return ""
    for d in sites:
        if host == d or host.endswith("." + d):
            return d
    return ""


def block_sites(sites, running):
    issue = ""
    for app in CHROMIUM + ["Safari"]:
        if app not in running:
            continue
        if app == "Safari":
            get = 'tell application "Safari" to if (count of windows) > 0 then return URL of current tab of front window'
            put = 'tell application "Safari" to set URL of current tab of front window to "%s"'
        else:
            get = 'tell application "%s" to if (count of windows) > 0 then return URL of active tab of front window' % app
            put = 'tell application "%s" to set URL of active tab of front window to "%%s"' % app
        code, out, err = osa_full(get)
        if code != 0:
            if "-1743" in err or "not allowed" in err.lower():
                issue = "Allow Flowtide Timer to control %s in System Settings > Privacy & Security > Automation." % app
            continue
        hit = host_blocked(out, sites) if out else ""
        if hit:
            osa_full(put % BLOCKED_URL)
            record_event("site", hit)
    site_issue["text"] = issue


def loop():
    while True:
        time.sleep(CYCLE_S)
        now = time.time()
        if now - last_request[0] > IDLE_EXIT_S:
            os._exit(0)
        with lock:
            if state["active"] and (now > state["until"] or now - state["seen"] > HEARTBEAT_S):
                state["active"] = False
            active, blocked, mode = state["active"], list(state["blocked"]), state["mode"]
            sites = list(state["sites"])
        if not active or not (blocked or sites):
            site_issue["text"] = ""
            continue
        running = running_apps()
        if not running:   # macOS refused: without this permission nothing can be blocked
            site_issue["text"] = "Allow Flowtide Timer to control System Events in System Settings > Privacy & Security > Automation."
            continue
        site_issue["text"] = ""
        if sites:
            block_sites(sites, running)
        for name in blocked:
            if name in running and name not in PROTECTED and name != HOST_APP:
                block(name, mode)
                record_event("app", name)


class Handler(BaseHTTPRequestHandler):
    server_version = "FlowtideHelper"

    def log_message(self, *args):
        pass

    def _ok_host(self):
        return self.headers.get("Host", "") in VALID_HOSTS

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except BrokenPipeError:
            pass

    def do_GET(self):
        last_request[0] = time.time()
        if not self._ok_host():
            return self._send(403, {"error": "bad host"})
        if self.path in ("/", "/index.html"):
            try:
                with open(os.path.join(HERE, "index.html"), "rb") as f:
                    page = f.read()
                saved = json.dumps(read_store()).replace("<", "\\u003c").encode()
                return self._send(200, page.replace(PLACEHOLDER, saved, 1), "text/html; charset=utf-8")
            except OSError:
                return self._send(404, {"error": "missing page"})
        if self.path.split("?")[0] == "/blocked":
            page = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
                    "<title>Blocked</title><body style=\"font-family:system-ui;display:grid;place-items:center;height:100vh;margin:0;"
                    "background:#141211;color:#f2ede6;text-align:center\"><div><h1>なんでやねん！今は集中の時間や！</h1><p style=\"opacity:.7\">Blocked during your focus session</p>"
                    "<p>This site is blocked by Flowtide Timer. Pause or finish the session to open it.</p></div>")
            return self._send(200, page.encode(), "text/html; charset=utf-8")
        if self.path == "/api/ping":
            return self._send(200, {"ok": True, "helper": "flowtide", "v": 8, "host": HOST_APP})
        if self.path.split("?")[0] == "/api/events":
            try:
                after = int(self.path.split("after=")[1].split("&")[0]) if "after=" in self.path else 0
            except ValueError:
                after = 0
            with lock:
                fresh = [e for e in events if e["id"] > after]
                last = event_seq[0]
            return self._send(200, {"ok": True, "last": last, "events": fresh})
        if self.path == "/api/notion/check":
            if not read_token():
                return self._send(200, {"ok": False, "error": "no_token"})
            code, res = notion("GET", "/databases/" + NOTION_DB)
            return self._send(200, {"ok": code == 200, "error": "" if code == 200 else res.get("error", "error")})
        if self.path == "/api/notion/status":
            return self._send(200, {"ok": True, "hasToken": bool(read_token())})
        if self.path == "/api/notion/totals":
            code, res = notion_totals()
            return self._send(200, {"ok": True, "rows": res["rows"]} if code == 200 else {"ok": False, "error": res.get("error", "error")})
        if self.path == "/api/apps":
            running = running_apps()
            apps = [{"name": n, "running": n in running, "locked": n == HOST_APP}
                    for n in installed_apps()]
            if HOST_APP and HOST_APP not in {a["name"] for a in apps}:
                apps.append({"name": HOST_APP, "running": True, "locked": True})
            return self._send(200, {"apps": apps})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        last_request[0] = time.time()
        if not self._ok_host():
            return self._send(403, {"error": "bad host"})
        origin = self.headers.get("Origin")
        if origin is not None and origin not in VALID_ORIGINS:
            return self._send(403, {"error": "bad origin"})
        if self.path not in ("/api/state", "/api/store", "/api/notion/log", "/api/notion/token", "/api/front") \
                or "application/json" not in self.headers.get("Content-Type", ""):
            return self._send(400, {"error": "bad request"})
        if self.path == "/api/front":
            ok = False
            if HOST_APP and re.fullmatch(r"[A-Za-z0-9 .\-]{1,60}", HOST_APP):
                try:
                    subprocess.run(["osascript", "-e", 'tell application "%s" to activate' % HOST_APP],
                                   capture_output=True, timeout=8)
                    ok = True
                except (OSError, subprocess.SubprocessError):
                    pass
            return self._send(200, {"ok": ok})
        if self.path in ("/api/notion/log", "/api/notion/token"):
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 65536)
                item = json.loads(self.rfile.read(length) or b"{}")
                if self.path == "/api/notion/token":
                    token = str(item.get("token", "")).strip()
                    if not (20 <= len(token) <= 300) or " " in token:
                        return self._send(200, {"ok": False, "error": "bad_token"})
                    save_token(token)
                    return self._send(200, {"ok": True})
                code, res = notion_log(item)
                return self._send(200, {"ok": True} if code in (200, 201) else {"ok": False, "error": res.get("error", "error")})
            except (ValueError, TypeError, OSError):
                return self._send(200, {"ok": False, "error": "bad_request"})
        if self.path == "/api/store":
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 300000)
                item = json.loads(self.rfile.read(length) or b"{}")
                key = item.get("key")
                if not isinstance(key, str) or not key.startswith("flowtide.") or len(key) > 64:
                    return self._send(400, {"error": "bad key"})
                return self._send(200, {"ok": write_store_key(key, item.get("value"))})
            except (ValueError, OSError):
                return self._send(400, {"error": "bad json"})
        try:
            length = min(int(self.headers.get("Content-Length", "0")), 65536)
            body = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, OSError):
            return self._send(400, {"error": "bad json"})
        valid = set(installed_apps())
        blocked = [n for n in body.get("blocked", []) if isinstance(n, str) and n in valid and n != HOST_APP]
        mode = body.get("mode") if body.get("mode") in ("hide", "quit") else "hide"
        try:
            until = float(body.get("until", 0)) / 1000.0
        except (TypeError, ValueError):
            until = 0.0
        sites = [d.strip().lower() for d in body.get("sites", []) if isinstance(d, str)]
        sites = [d for d in sites if SITE_RE.match(d)][:100]
        active = bool(body.get("active")) and bool(blocked or sites) and until > time.time()
        with lock:
            state.update(active=active, blocked=blocked, sites=sites, mode=mode, until=until, seen=time.time())
        return self._send(200, {"ok": True, "active": active, "blocking": len(blocked), "sites": len(sites), "issue": site_issue["text"]})


def main():
    threading.Thread(target=loop, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
