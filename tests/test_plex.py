"""Plex: whose sessions count, reading posters (stdlib PNG), the colours and motion picked, and the hand-over
between the poster look and the theme. No network: Plex's replies are fixtures and fakes."""
import time
import colorsys
import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from gamedaylights import engine as eng
from gamedaylights import plex
from gamedaylights.config import Config, State
from gamedaylights.effects import Show

SESSIONS = json.loads((Path(__file__).parent / "fixtures" / "plex_sessions.json").read_text())


def png(w, h, px, ctype=2, filters=(0, 1, 2, 3, 4), palette=None):
    """A small PNG encoder (all five row filters, in turn) to test the decoder with."""
    ch = {2: 3, 6: 4, 3: 1}[ctype]
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            p = px[y * w + x]
            row += bytes([palette.index(p)]) if ctype == 3 else bytes(p) + (b"\xff" if ctype == 6 else b"")
        rows.append(row)
    raw, prev = bytearray(), bytearray(w * ch)
    for y, row in enumerate(rows):
        f = filters[y % len(filters)]
        out = bytearray()
        for i, v in enumerate(row):
            a = row[i - ch] if i >= ch else 0
            b, c = prev[i], (prev[i - ch] if i >= ch else 0)
            pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
            pred = [0, a, b, (a + b) // 2, a if pa <= pb and pa <= pc else b if pb <= pc else c][f]
            out.append((v - pred) & 255)
        raw += bytes([f]) + out
        prev = row

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    body = chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, ctype, 0, 0, 0))
    if ctype == 3:
        body += chunk(b"PLTE", b"".join(bytes(p) for p in palette))
    return b"\x89PNG\r\n\x1a\n" + body + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")


def poster(regions, n=2000):
    """Pixels: [(share, (r, g, b))]."""
    out = []
    for share, c in regions:
        out += [c] * int(n * share)
    return out


def hsv(c):
    return colorsys.rgb_to_hsv(*(x / 255 for x in c[:3]))


class TestSessions(unittest.TestCase):
    def test_owner_only_by_default(self):
        mine = plex.own_sessions(SESSIONS, ["1"])
        self.assertEqual([m["title"] for m in mine], ["Another Movie", "Pilot"])   # playing before paused
        self.assertEqual(plex.others(SESSIONS, ["1"]), 2)   # the friend's movie and the owner's music track

    def test_friend_is_ignored_and_can_be_allowed(self):
        self.assertFalse(any(m["User"]["id"] == "7" for m in plex.own_sessions(SESSIONS, ["1"])))
        self.assertEqual([m["title"] for m in plex.own_sessions(SESSIONS, ["Friend"])], ["A Friend's Movie"])
        self.assertEqual(plex.own_sessions(SESSIONS, []), [])
        self.assertEqual(plex.own_sessions({}, ["1"]), [])

    def test_only_the_living_room_player(self):
        lookups = []

        def resolve(h):
            lookups.append(h)
            return {"living-room.localdomain": "192.0.2.62"}[h.lower()]
        keys = plex.player_keys(["Living-Room.localdomain"], resolve)
        self.assertIn("192.0.2.62", keys)
        mine = plex.own_sessions(SESSIONS, ["1"], keys)
        self.assertEqual([m["title"] for m in mine], ["Another Movie"])   # the bedroom Apple TV is ignored
        self.assertEqual(plex.others(SESSIONS, ["1"], keys), 3)
        self.assertEqual(lookups, ["Living-Room.localdomain"])   # looked up at check time

    def test_hostname_lookup_fails_uses_last_address(self):
        plex.player_keys(["tv.example"], lambda h: "192.0.2.41")
        def down(h):
            raise OSError("no DNS")
        keys = plex.player_keys(["tv.example"], down)
        self.assertEqual([m["title"] for m in plex.own_sessions(SESSIONS, ["1"], keys)], ["Pilot"])

    def test_players_by_name_id_or_address(self):
        for p in ("BEDROOM-PLEX", "192.0.2.41"):
            self.assertEqual([m["title"] for m in plex.own_sessions(SESSIONS, ["1"], plex.player_keys([p]))], ["Pilot"])
        both = plex.own_sessions(SESSIONS, ["1"], plex.player_keys(["apple tv"]))   # a shared name matches both
        self.assertEqual(len(both), 2)
        self.assertEqual(len(plex.own_sessions(SESSIONS, ["1"], plex.player_keys([]))), 2)   # empty: any player

    def test_players_now_lists_only_yours(self):
        now = plex.players_now(SESSIONS, ["1"])
        self.assertEqual(sorted(p["address"] for p in now), ["192.0.2.41", "192.0.2.62"])

    def test_episode_uses_the_show_poster(self):
        ep = next(m for m in SESSIONS["MediaContainer"]["Metadata"] if m["type"] == "episode")
        self.assertEqual(plex.image_paths(ep)[0], "/library/metadata/59/thumb/2")
        self.assertEqual(plex.image_paths(ep)[-1], "/library/metadata/59/art/2")
        self.assertEqual(plex.title_of(ep), "Example Show S1E1")
        mv = SESSIONS["MediaContainer"]["Metadata"][0]
        self.assertEqual(plex.image_paths(mv), ["/library/metadata/50/thumb/111", "/library/metadata/50/art/111"])
        self.assertEqual(plex.title_of(mv), "A Friend's Movie (2020)")


class TestPNG(unittest.TestCase):
    def test_every_filter_rgb_and_rgba(self):
        w, h = 7, 10
        px = [((x * 37 + y * 11) % 256, (x * y * 5) % 256, (255 - x * 20 - y) % 256) for y in range(h) for x in range(w)]
        for ctype in (2, 6):
            self.assertEqual(plex.decode_png(png(w, h, px, ctype)), (w, h, px))

    def test_palette(self):
        pal = [(10, 20, 30), (200, 0, 0), (0, 0, 255)]
        px = [pal[(i * 7) % 3] for i in range(24)]
        self.assertEqual(plex.decode_png(png(6, 4, px, 3, palette=pal))[2], px)

    def test_not_png(self):
        self.assertIsNone(plex.decode_png(b"\xff\xd8\xff\xe0 a jpeg"))


class TestColours(unittest.TestCase):
    def check_bright(self, cols):
        self.assertLessEqual(len(cols), 5)
        for c in cols:
            h, s, v = hsv(c)
            self.assertGreaterEqual(v, 0.85, c)    # lifted: nothing near-black on the tree
            self.assertGreaterEqual(s, 0.3, c)

    def test_warm_poster(self):
        look = plex.pick_colours(poster([(0.5, (5, 5, 5)), (0.3, (180, 40, 10)), (0.2, (230, 150, 20))]))
        self.assertEqual((look["motion"], look["period"]), ("warm", 30))
        self.check_bright(look["cols"])
        h = hsv(look["cols"][0])[0]
        self.assertTrue(h < 0.06 or h > 0.95, look)   # the main colour is the red, not the black

    def test_dark_blue_poster_is_slowest(self):
        look = plex.pick_colours(poster([(0.7, (8, 12, 30)), (0.25, (20, 50, 120)), (0.05, (200, 200, 200))]))
        self.assertEqual((look["motion"], look["period"]), ("cool", 55))
        self.check_bright(look["cols"])
        self.assertTrue(0.55 < hsv(look["cols"][0])[0] < 0.7)

    def test_mixed_poster_keeps_its_hues(self):
        look = plex.pick_colours(poster([(0.4, (30, 140, 60)), (0.3, (200, 30, 40)), (0.2, (240, 200, 40)),
                                         (0.1, (128, 128, 128))]))
        self.assertEqual((look["motion"], look["period"]), ("calm", 40))
        self.assertEqual(len(look["cols"]), 3)
        self.assertTrue(0.25 < hsv(look["cols"][0])[0] < 0.45)   # green covers the most
        self.check_bright(look["cols"])
        self.assertAlmostEqual(sum(look["weights"]), 1.0, places=2)

    def test_many_hues_capped_at_five(self):
        cols = [tuple(int(c * 255) for c in colorsys.hsv_to_rgb(i / 12, 0.9, 0.8)) for i in range(12)]
        look = plex.pick_colours(poster([(1 / 12, c) for c in cols]))
        self.assertLessEqual(len(look["cols"]), 5)

    def test_one_hue_gets_shades(self):
        look = plex.pick_colours(poster([(0.6, (0, 0, 0)), (0.4, (150, 20, 120))]))
        self.assertEqual(len(look["cols"]), 3)
        self.assertEqual(len(set(look["cols"])), 3)

    def test_black_and_white_poster(self):
        look = plex.pick_colours(poster([(0.5, (0, 0, 0)), (0.3, (120, 120, 120)), (0.2, (250, 250, 250))]))
        self.assertEqual(look["cols"], plex.WHITES)

    def test_slots_follow_the_weights(self):
        s = plex.slots([(255, 0, 0), (0, 255, 0), (0, 0, 255)], [0.6, 0.3, 0.1])
        self.assertEqual(len(s), 8)
        self.assertEqual(s.count((255, 0, 0, 0)), 5)
        self.assertEqual(s.count((0, 0, 255, 0)), 1)

    def test_tree_is_smooth_and_never_dark(self):
        """No flicker: from one frame to the next (20 a second) no bulb changes by more than a few levels,
        and nothing goes dark."""
        class L:   # a 120-LED spiral
            n, y, a = 120, [i / 119 for i in range(120)], [(i * 7 / 119) % 1 for i in range(120)]
        sh = Show(L())
        for period in (30, 40, 55):
            sh.poster_look = {"slots": plex.slots([(255, 40, 0), (40, 255, 0), (0, 60, 255)], [0.5, 0.3, 0.2]),
                              "period": period}
            prev = None
            for t in range(0, 1200):
                f = sh.poster(t / 20, 0)
                self.assertTrue(all(max(c) > 150 for c in f))
                if prev:
                    self.assertLess(max(abs(x - y) for a, b in zip(f, prev) for x, y in zip(a, b)), 20)
                prev = f


    def test_intermission_is_smooth_and_never_dark(self):
        class L:
            n, y, a = 120, [i / 119 for i in range(120)], [(i * 7 / 119) % 1 for i in range(120)]
        sh = Show(L())
        sh.poster_look = {"slots": plex.slots([(242, 0, 5), (255, 56, 0), (0, 60, 255)], [0.6, 0.2, 0.2])}
        prev = None
        for t in range(0, 400):
            f = sh.intermission(t / 20, 0)
            self.assertTrue(all(max(c) > 15 for c in f))   # the low wash between the ribbon: never black
            if prev:
                self.assertLess(max(abs(x - y) for a, b in zip(f, prev) for x, y in zip(a, b)), 20)
            prev = f
        top = [c for c, y in zip(f, L.y) if y > 0.93]
        self.assertTrue(all(c[3] > 200 for c in top))   # strong warm glow at the top
        low = [c for c, y in zip(f, L.y) if y < 0.75]
        self.assertGreater(max(c[3] for c in low), 180)   # the gold ribbon (white LEDs on) ...
        self.assertLess(min(sum(c) for c in low), 60)    # ... over the poster colours turned right down

    def test_ribbon_rises_one_turn_in_5_s(self):
        class L:
            n, y, a = 60, [i / 59 for i in range(60)], [(i * 5 / 59) % 1 for i in range(60)]
        sh = Show(L())
        sh.poster_look = {"slots": plex.slots([(0, 60, 255)], [1.0])}
        r = lambda f: [tuple(round(x, 3) for x in c) for c in f]
        self.assertEqual(r(sh.intermission(3.0, 0)), r(sh.intermission(8.0, 0)))
        self.assertNotEqual(r(sh.intermission(3.0, 0)), r(sh.intermission(5.5, 0)))


class FakeEngine:
    def __init__(self):
        self.poster, self.status, self.sets = None, {"game": None}, []

    def set_poster(self, look):
        self.poster = look
        self.sets.append(look and look["title"])


class TestPoller(unittest.TestCase):
    def make(self, sessions, enabled=True):
        cfg = Config(Path(tempfile.mkdtemp()) / "c.json")
        cfg["plex"] = {"enabled": enabled, "url": "http://plex:32400", "token": "t", "users": ["1"]}
        e = FakeEngine()
        p = plex.Plex(cfg, e)
        img = png(4, 6, [(200, 40, 10)] * 12 + [(240, 160, 20)] * 12)
        p.fetched = []

        def get(path, s=None, accept=None, timeout=8):
            p.fetched.append(path.split("?")[0] + ("?" + path.split("url=")[-1] if "url=" in path else ""))
            return json.dumps(p.sessions).encode() if path == "/status/sessions" else img
        p.get, p.sessions = get, sessions
        return p, e

    def test_owner_watching_then_stopping(self):
        p, e = self.make(SESSIONS)
        p.tick(1000)
        self.assertEqual(e.poster["title"], "Another Movie (1999)")
        self.assertEqual(p.status["state"], "matching")
        self.assertEqual(p.status["others"], 2)
        self.assertEqual(e.poster["motion"], "warm")
        self.assertIsNone(e.poster["hue_fx"])
        p.tick(1010)   # same poster: not fetched again
        self.assertEqual(sum("transcode" in f for f in p.fetched), 1)
        p.sessions = {"MediaContainer": {"Metadata": SESSIONS["MediaContainer"]["Metadata"][:1]}}   # only the friend
        p.tick(1020)
        self.assertIsNotNone(e.poster)   # (could be a blip: wait GRACE)
        p.tick(1020 + plex.GRACE + 1)
        self.assertIsNone(e.poster)
        self.assertEqual(p.status["state"], "idle")

    def test_paused_then_resumed(self):
        ep = next(m for m in SESSIONS["MediaContainer"]["Metadata"] if m["type"] == "episode")   # paused
        p, e = self.make({"MediaContainer": {"Metadata": [ep]}})
        p.tick(1000)
        self.assertTrue(e.poster["paused"])
        self.assertEqual(p.status["state"], "paused")
        p.sessions = {"MediaContainer": {"Metadata": [dict(ep, Player={"state": "playing"})]}}
        p.tick(1003)
        self.assertFalse(e.poster["paused"])
        self.assertEqual(p.status["state"], "matching")

    def test_other_player_ignored(self):
        p, e = self.make(SESSIONS)
        p.cfg["plex"]["players"] = ["BEDROOM-PLEX"]
        p.tick(1000)
        self.assertEqual(e.poster["title"], "Example Show S1E1")
        self.assertTrue(e.poster["paused"])
        self.assertEqual([x["on"] for x in p.status["players_now"]], [False, True] if p.status["players_now"][0]["id"] != "BEDROOM-PLEX" else [True, False])
        p.cfg["plex"]["players"] = ["192.0.2.99"]   # a TV that isn't playing anything
        p.tick(1003)
        p.tick(1003 + plex.GRACE + 1)
        self.assertIsNone(e.poster)

    def test_friend_alone_changes_nothing(self):
        p, e = self.make({"MediaContainer": {"Metadata": SESSIONS["MediaContainer"]["Metadata"][:1]}})
        p.tick(1000)
        self.assertEqual(e.sets, [])
        self.assertFalse(any("transcode" in f for f in p.fetched))
        self.assertEqual((p.status["state"], p.status["others"]), ("idle", 1))

    def test_off(self):
        p, e = self.make(SESSIONS, enabled=False)
        p.tick(1000)
        self.assertEqual(p.fetched, [])
        self.assertEqual(p.status["state"], "off")

    def test_token_never_reaches_the_browser(self):
        p, _ = self.make(SESSIONS)
        pub = p.cfg.public()
        self.assertNotIn("token", pub["plex"])
        self.assertTrue(pub["plex"]["token_set"])
        self.assertEqual(p.cfg["plex"]["token"], "t")   # (still saved)


class TestCredits(unittest.TestCase):
    AVATAR = {"duration": 11826000, "Marker": [{"type": "intro", "startTimeOffset": 0},
                                              {"type": "credits", "startTimeOffset": 300000},   # opening credits
                                              {"type": "credits", "startTimeOffset": 11412000},
                                              {"type": "credits", "startTimeOffset": 11658000, "final": True}]}

    def test_first_closing_marker(self):
        self.assertEqual(plex.credits_start(self.AVATAR), (11412000, "marker"))
        self.assertEqual(plex.credits_start({"duration": 5826000, "Marker": [{"type": "credits", "startTimeOffset": 5586000,
                                                                              "final": True}]}), (5586000, "marker"))

    def test_no_marker_guesses_the_last_4_percent(self):
        self.assertEqual(plex.credits_start({"duration": 6000000}), (5760000, "estimate"))
        self.assertEqual(plex.credits_start({"duration": 6000000, "Marker": [{"type": "credits", "startTimeOffset": 60000}]}),
                         (5760000, "estimate"))
        self.assertEqual(plex.credits_start({}), (None, None))

    def make(self, offset, state="playing"):
        cfg = Config(Path(tempfile.mkdtemp()) / "c.json")
        cfg["plex"] = {"enabled": True, "url": "http://plex:32400", "token": "t", "users": ["1"]}
        p = plex.Plex(cfg, FakeEngine())
        img = png(2, 2, [(30, 60, 200)] * 4)
        mv = {"type": "movie", "title": "Big Movie", "ratingKey": "7", "duration": self.AVATAR["duration"],
              "thumb": "/library/metadata/7/thumb/1", "User": {"id": "1"}, "Player": {"state": state}}
        p.fetched, p.mv = [], mv

        def get(path, s=None, accept=None, timeout=8):
            p.fetched.append(path)
            if path == "/status/sessions":
                return json.dumps({"MediaContainer": {"Metadata": [dict(p.mv, viewOffset=p.offset)]}}).encode()
            if path.startswith("/library/metadata/7?includeMarkers=1"):
                return json.dumps({"MediaContainer": {"Metadata": [self.AVATAR]}}).encode()
            return img
        p.get, p.offset = get, offset
        return p

    def test_credits_on_paused_and_rewound(self):
        p = self.make(5000000)
        p.tick(1000)
        st = p.status
        self.assertEqual((st["credits"], st["credits_at"], st["position"], st["duration"]), (False, 11412, 5000, 11826))
        p.offset = 11500000
        p.tick(1003)
        self.assertTrue(p.status["credits"])
        p.mv["Player"] = {"state": "paused"}   # paused in the credits: still the credits
        p.tick(1006)
        self.assertTrue(p.status["credits"])
        p.offset = 11000000                    # rewound
        p.tick(1009)
        self.assertFalse(p.status["credits"])
        self.assertEqual(sum("includeMarkers" in f for f in p.fetched), 1)   # markers fetched once

    def test_cleared_when_you_stop(self):
        p = self.make(11500000)
        p.tick(1000)
        p.get = lambda path, s=None, accept=None, timeout=8: b'{"MediaContainer": {}}'
        p.tick(1000 + plex.GRACE + 1)
        self.assertEqual((p.status["credits"], p.status["position"]), (False, None))


class TestEngineHandOver(unittest.TestCase):
    def test_poster_wins_over_the_theme_then_gives_it_back(self):
        d = Path(tempfile.mkdtemp())
        cfg, state = Config(d / "config.json"), State(d / "state.json")
        cfg.update(theme="x_vintage", devices=[{"id": "p", "type": "preview", "leds": 30}])
        e = eng.Engine(cfg, state)
        e.load_devices()
        drawn = []
        e.frames = lambda fn, length, t0, until: (drawn.append(fn), setattr(e, "fade", None), e.draw(fn, 1.0))
        self.assertTrue(e.theme_tick())
        self.assertEqual(e.status["theme_now"], "Vintage bulbs")
        look = plex.pick_colours(poster([(0.6, (30, 60, 200)), (0.4, (10, 10, 10))]))
        look.update(key="/x", title="Blue Movie", slots=plex.slots(look["cols"], look["weights"]), hue_fx=None)
        e.set_poster(look)
        self.assertTrue(e.theme_tick())
        self.assertEqual(drawn[-1], "poster")
        self.assertEqual(e.status["theme_now"], "Matching Blue Movie")
        f = e.last_frame["p"]
        self.assertTrue(all(c[2] > c[0] for c in f))   # blue all over
        hue_before = e.theme.get("hue")
        e.set_poster(dict(look, paused=True))   # paused: intermission, a 3 s cross-fade, Hue left alone
        self.assertTrue(e.theme_tick())
        self.assertEqual((drawn[-1], e.status["theme_now"]), ("intermission", "Intermission: Blue Movie"))
        self.assertEqual(e.theme.get("hue"), hue_before)
        e.fade = None
        e.set_poster(dict(look, paused=False))
        e.frames = lambda fn, length, t0, until: drawn.append(fn)
        self.assertTrue(e.theme_tick())
        self.assertEqual((drawn[-1], e.fade["len"]), ("poster", eng.PAUSE_FADE))
        e.set_poster(None)
        self.assertTrue(e.theme_tick())
        self.assertEqual(e.fade["len"], eng.POSTER_FADE)
        self.assertEqual((drawn[-1], e.status["theme_now"]), ("x_vintage", "Vintage bulbs"))

    def test_poster_without_a_theme_then_lights_go_back(self):
        d = Path(tempfile.mkdtemp())
        cfg, state = Config(d / "config.json"), State(d / "state.json")
        cfg.update(theme=None, devices=[{"id": "p", "type": "preview", "leds": 30}])
        e = eng.Engine(cfg, state)
        e.load_devices()
        e.frames = lambda fn, length, t0, until: e.draw(fn, 1.0)
        self.assertFalse(e.theme_tick())
        e.set_poster({"key": "/y", "title": "T", "cols": [(255, 0, 0)], "slots": [(255, 0, 0, 0)], "motion": "glow"})
        self.assertTrue(e.theme_tick())
        self.assertTrue(e.pixels[0].active)
        e.set_poster(None)
        self.assertFalse(e.theme_tick())
        self.assertFalse(e.pixels[0].active)


if __name__ == "__main__":
    unittest.main()


class TestOtherApps(unittest.TestCase):
    """Home Assistant tells us what the Apple TV plays in other apps; TMDB has the poster."""

    def make(self, sessions=None, enabled=True):
        cfg = Config(Path(tempfile.mkdtemp()) / "c.json")
        cfg["plex"] = {"enabled": enabled, "url": "http://plex:32400", "token": "t", "users": ["1"],
                       "seerr_url": "http://seerr:5055", "seerr_key": "k"}
        e = FakeEngine()
        p = plex.Plex(cfg, e)
        img = png(4, 6, [(20, 60, 220)] * 24)
        p.searches = []

        def get(path, s=None, accept=None, timeout=8):
            return json.dumps(p.sessions).encode() if path == "/status/sessions" else img
        p.get, p.sessions = get, sessions or {"MediaContainer": {}}
        p.results = [{"mediaType": "movie", "title": "Cars 2", "releaseDate": "2011-06-11", "posterPath": "/c2.jpg"},
                     {"mediaType": "tv", "name": "My Two Cars", "posterPath": "/x.jpg"}]
        p.search = lambda q, s: p.searches.append(q) or p.results
        plex.urllib.request.urlopen = self.fake_open(img)
        return p, e

    def fake_open(self, img):
        class R:
            def __init__(self, b): self.b = b
            def read(self): return self.b
            def __enter__(self): return self
            def __exit__(self, *a): pass
        return lambda req, timeout=8: R(img)

    def setUp(self):
        self.real_open = plex.urllib.request.urlopen
        self.real_thread = plex.threading.Thread
        plex.threading.Thread = lambda target, daemon=True, **k: type("T", (), {"start": lambda s: None})()

    def tearDown(self):
        plex.urllib.request.urlopen = self.real_open
        plex.threading.Thread = self.real_thread

    def test_disney_title_gets_its_poster(self):
        p, e = self.make()
        p.now_playing({"app": "Disney+", "title": "Cars 2", "state": "playing", "duration": 6415})
        p.tick(time.time())
        self.assertEqual(e.poster["title"], "Cars 2 (2011)")
        self.assertEqual(e.poster["key"], "tmdb:/c2.jpg")
        self.assertFalse(e.poster["paused"])
        p.now_playing({"app": "Disney+", "title": "Cars 2", "state": "paused", "duration": 6415})
        p.tick(time.time())
        self.assertTrue(e.poster["paused"])
        self.assertEqual(p.searches, ["Cars 2"])   # looked up once

    def test_series_prefers_the_show(self):
        p, e = self.make()
        p.results = [{"mediaType": "movie", "title": "Peppa Pig: Holiday", "posterPath": "/m.jpg"},
                     {"mediaType": "tv", "name": "Peppa Pig", "firstAirDate": "2004-05-31", "posterPath": "/pp.jpg"}]
        p.now_playing({"app": "Prime Video", "title": "Muddy Puddles", "series": "Peppa Pig", "state": "playing", "duration": 314})
        p.tick(time.time())
        self.assertEqual(e.poster["key"], "tmdb:/pp.jpg")

    def test_netflix_without_a_title_gets_netflix_colours(self):
        p, e = self.make()
        p.now_playing({"app": "Netflix", "state": "playing"})
        p.tick(time.time())
        self.assertEqual(e.poster["key"], "app:netflix")
        self.assertEqual(e.poster["cols"][0], (229, 9, 20))
        self.assertEqual(p.searches, [])

    def test_unknown_app_without_title_leaves_the_theme(self):
        p, e = self.make()
        p.now_playing({"app": "Some App", "state": "playing"})
        p.tick(time.time())
        self.assertIsNone(e.poster)

    def test_music_and_infuse_are_ignored(self):
        p, e = self.make()
        p.now_playing({"app": "Music", "title": "Song", "state": "playing", "type": "music"})
        self.assertIsNone(p.ext)
        p.now_playing({"app": "Infuse", "title": "Cars 2", "state": "playing"})
        self.assertIsNone(p.ext)

    def test_stopping_goes_back_after_the_grace(self):
        p, e = self.make()
        t = time.time()
        p.now_playing({"app": "Disney+", "title": "Cars 2", "state": "playing", "duration": 6415})
        p.tick(t)
        p.now_playing({"app": "Disney+", "state": "idle"})
        p.tick(t + 5)
        self.assertIsNotNone(e.poster)
        p.tick(t + plex.GRACE + 6)
        self.assertIsNone(e.poster)

    def test_your_plex_wins(self):
        p, e = self.make(SESSIONS)
        p.now_playing({"app": "Disney+", "title": "Cars 2", "state": "playing", "duration": 6415})
        p.tick(time.time())
        self.assertEqual(e.poster["title"], "Another Movie (1999)")

    def test_switch_off_means_no_poster(self):
        p, e = self.make(enabled=False)
        p.now_playing({"app": "Netflix", "state": "playing"})
        p.tick(time.time())
        self.assertIsNone(e.poster)

    def test_works_without_plex_set_up(self):
        p, e = self.make()
        p.cfg["plex"]["token"] = ""
        p.now_playing({"app": "Netflix", "state": "playing"})
        p.tick(time.time())
        self.assertEqual(e.poster["key"], "app:netflix")

    def test_keys_never_reach_the_browser(self):
        p, _ = self.make()
        p.cfg["plex"]["tmdb_key"] = "secret"
        pub = p.cfg.public()["plex"]
        self.assertNotIn("seerr_key", pub)
        self.assertNotIn("tmdb_key", pub)
        self.assertTrue(pub["seerr_key_set"] and pub["tmdb_key_set"])

    def test_best_result(self):
        r = [{"mediaType": "person", "name": "Cars 2"}, {"mediaType": "movie", "title": "Cars", "posterPath": "/a"},
             {"mediaType": "movie", "title": "Cars 2", "posterPath": "/b"}, {"mediaType": "tv", "name": "Cars 2"}]
        self.assertEqual(plex.best_result(r, "cars 2")["posterPath"], "/b")
        self.assertIsNone(plex.best_result([], "x"))
