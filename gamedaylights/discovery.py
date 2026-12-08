"""Find lights on the local network (stdlib only).

  Twinkly  UDP broadcast "discover" on port 5555
  WLED     mDNS _wled._tcp
  Hue      mDNS _hue._tcp, plus the discovery.meethue.com cloud lookup
  Nanoleaf mDNS _nanoleafapi._tcp
  Hue Sync Box  mDNS _huesync._tcp
  Home Assistant  mDNS _home-assistant._tcp (or, inside the add-on, the one we run in)
  Govee    LAN API multicast scan (needs "LAN Control" on in the Govee app)

Broadcast and multicast only reach the local network segment: in Docker this needs host networking.
Anything not found can be added by IP in the setup wizard.
"""
import concurrent.futures
import ipaddress
import socket
import struct
import time
import urllib.parse

from .util import http_json, log

MDNS_ADDR, MDNS_PORT = "224.0.0.251", 5353


# ---- Twinkly ----
def twinkly(timeout=2.0):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.settimeout(0.3)
    found = {}
    try:
        for _ in range(2):
            s.sendto(b"\x01discover", ("255.255.255.255", 5555))
            end = time.time() + timeout / 2
            while time.time() < end:
                try:
                    data, addr = s.recvfrom(1024)
                except socket.timeout:
                    continue
                if len(data) > 6 and data[4:6] == b"OK":
                    ip = ".".join(str(b) for b in reversed(data[0:4]))
                    found[ip] = {"type": "twinkly", "host": ip,
                                 "name": data[6:].split(b"\x00")[0].decode(errors="replace") or "Twinkly"}
    finally:
        s.close()
    return list(found.values())


# ---- mDNS ----
def _name(buf, off):
    """Decode a DNS name at off (with compression). Returns (labels, offset after the name)."""
    labels, jumped, end, hops = [], False, off, 0
    while True:
        if off >= len(buf) or hops > 50:
            raise ValueError("bad name")
        n = buf[off]
        if n & 0xC0 == 0xC0:
            if not jumped:
                end = off + 2
            off = ((n & 0x3F) << 8) | buf[off + 1]
            jumped, hops = True, hops + 1
            continue
        if n == 0:
            if not jumped:
                end = off + 1
            return labels, end
        labels.append(buf[off + 1:off + 1 + n].decode(errors="replace"))
        off += 1 + n


def mdns_query_packet(service):
    q = b"".join(bytes((len(p),)) + p.encode() for p in service.split(".") if p) + b"\x00"
    return struct.pack(">HHHHHH", 0, 0, 1, 0, 0, 0) + q + struct.pack(">HH", 12, 1)   # PTR, IN


def parse_mdns(buf):
    """Records in a response: [(type, name, data)]; PTR data = name, A data = ip, SRV data = (port, target)."""
    _, _, qd, an, ns, ar = struct.unpack(">HHHHHH", buf[:12])
    off = 12
    for _ in range(qd):
        _, off = _name(buf, off)
        off += 4
    out = []
    for _ in range(an + ns + ar):
        name, off = _name(buf, off)
        typ, _, _, ln = struct.unpack(">HHIH", buf[off:off + 10])
        off += 10
        rd = buf[off:off + ln]
        if typ == 12:
            data = ".".join(_name(buf, off)[0])
        elif typ == 1 and ln == 4:
            data = socket.inet_ntoa(rd)
        elif typ == 33:
            data = (struct.unpack(">H", rd[4:6])[0], ".".join(_name(buf, off + 6)[0]))
        else:
            data = None
        out.append((typ, ".".join(name), data))
        off += ln
    return out


def mdns(service, timeout=2.0):
    """Instances of an mDNS service: [{"name", "ip"}]. Asks with a 'legacy unicast' query (answers come straight
    back to our port) and also listens on 5353 for multicast answers when that port is free to share."""
    socks = []
    q = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    q.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
    socks.append(q)
    try:
        m = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        m.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            m.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        m.bind(("", MDNS_PORT))
        m.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                     socket.inet_aton(MDNS_ADDR) + socket.inet_aton("0.0.0.0"))
        socks.append(m)
    except OSError:
        pass
    for s in socks:
        s.settimeout(0.2)
    pkt = mdns_query_packet(service)
    found = {}
    want = service.rstrip(".").lower()
    try:
        for attempt in range(2):
            q.sendto(pkt, (MDNS_ADDR, MDNS_PORT))
            end = time.time() + timeout / 2
            while time.time() < end:
                for s in socks:
                    try:
                        buf, addr = s.recvfrom(9000)
                    except (socket.timeout, OSError):
                        continue
                    try:
                        recs = parse_mdns(buf)
                    except Exception:
                        continue
                    ptrs = [d for t, n, d in recs if t == 12 and n.lower() == want]
                    if not ptrs:
                        continue
                    a = [d for t, n, d in recs if t == 1]
                    ip = a[0] if a else addr[0]
                    found[ip] = {"name": ptrs[0][:-len(want) - 1] if ptrs[0].lower().endswith(want) else ptrs[0],
                                 "ip": ip}
    finally:
        for s in socks:
            s.close()
    return list(found.values())


# ---- per type ----
def wled(timeout=2.0):
    return [{"type": "wled", "host": d["ip"], "name": d["name"]} for d in mdns("_wled._tcp.local", timeout)]


def nanoleaf(timeout=2.0):
    return [{"type": "nanoleaf", "host": d["ip"], "name": d["name"]} for d in mdns("_nanoleafapi._tcp.local", timeout)]


def syncbox(timeout=2.0):
    return [{"type": "syncbox", "host": d["ip"], "name": d["name"]} for d in mdns("_huesync._tcp.local", timeout)]


def govee(timeout=2.0):
    from .drivers.govee import discover
    return discover(timeout)


def hue(timeout=2.0):
    found = {d["ip"]: {"type": "hue", "host": d["ip"], "name": d["name"]} for d in mdns("_hue._tcp.local", timeout)}
    try:   # Philips' cloud lookup: works when multicast doesn't (rate limited; fine for a wizard)
        for b in http_json("https://discovery.meethue.com/", timeout=4) or []:
            ip = b.get("internalipaddress")
            if ip and ip not in found:
                found[ip] = {"type": "hue", "host": ip, "name": "Hue bridge"}
    except Exception as e:
        log("hue cloud discovery:", e)
    return list(found.values())


def homeassistant(timeout=2.0):
    from .drivers.homeassistant import discover
    return discover(timeout)


def sonos(timeout=2.0):
    from .drivers.sonos import discover
    return discover(timeout)


def all_devices(timeout=2.5):
    """Everything we can find, probed for details (name, LED count). Runs the scans in parallel."""
    from .drivers import PROBES
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        scans = [ex.submit(f, timeout) for f in (twinkly, wled, hue, nanoleaf, govee, homeassistant, sonos, syncbox)]
        found = []
        for s in scans:
            try:
                found += s.result()
            except Exception as e:
                log("discovery error:", e)
        probed = list(ex.map(lambda d: _probe(PROBES, d), found))
    return [d for d in probed if d]


def _probe(probes, d):
    try:
        return dict(d, **probes[d["type"]](d["host"]))
    except Exception as e:
        return dict(d, error=str(e))


def probe_host(host, types=("twinkly", "wled", "hue", "nanoleaf", "govee", "homeassistant", "sonos", "syncbox")):
    """What is at this IP? For devices added by hand."""
    from .drivers import PROBES
    name = urllib.parse.urlsplit(host if "//" in host else "//" + host).hostname or host   # URL / host:port
    try:
        ipaddress.ip_address(name)
    except ValueError:
        try:
            socket.gethostbyname(name)
        except OSError:
            raise ValueError(f"can't find {name}")
    for t in types:
        try:
            return PROBES[t](host)
        except Exception:
            continue
    return None
