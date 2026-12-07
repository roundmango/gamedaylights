"""Small shared helpers: logging, HTTP JSON, atomic file writes."""
import datetime
import json
import os
import ssl
import tempfile
import urllib.error
import urllib.request

USER_AGENT = "gamedaylights"
_INSECURE = ssl._create_unverified_context()   # Hue bridges use a self-signed certificate


def log(*a):
    print(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def http_json(url, body=None, method=None, headers=None, timeout=5, insecure=False):
    """GET (or POST/PUT with a JSON body) and decode the JSON reply."""
    h = {"User-Agent": USER_AGENT, "Content-Type": "application/json"}
    h.update(headers or {})
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    ctx = _INSECURE if insecure else None
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as f:
        raw = f.read()
    return json.loads(raw) if raw else None


def write_json_private(path, obj):
    """Write JSON atomically, readable only by the owner (it may hold device keys)."""
    path = str(path)
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f, indent=2, sort_keys=True)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
