# How GamedayLights works

GamedayLights watches a live game and makes your lights celebrate when your team scores, **at the moment
you see it on your TV**. That timing is the hard part, and most of this page explains it. The rest
covers how the effects are drawn, how each kind of light is driven and put back afterwards, and how
setup finds your lights.

<p align="center">
  <img src="images/touchdown.gif" width="250" alt="Touchdown effect on a virtual tree">
  <img src="images/goal.gif" width="250" alt="Hockey goal effect">
  <img src="images/opponent.gif" width="250" alt="Opponent field goal in their colours">
</p>

*These are rendered from the real effect code onto a virtual 250-LED tree (`tools/render_demo.py`).*

---

## The pieces

```mermaid
flowchart LR
    ESPN[(ESPN scoreboard<br/>+ play-by-play)] -->|poll every 3-10 s| Engine
    Phone[Phone web page] <-->|taps, settings, status| Server[Web server]
    Server <--> Engine[Game engine]
    Engine -->|frames, 20 fps| Pixels[Twinkly / WLED / Nanoleaf / preview]
    Engine -->|colour commands| Hue[Hue bridge / Govee]
    Engine <--> Data[(data/config.json<br/>data/state.json)]
```

It's one Python process using only the standard library:

| Module | Job |
|---|---|
| `engine.py` | The game loop: polls scores, schedules effects, drives the lights |
| `leagues/` | ESPN client, plus the rules for each sport (what a score means, which plays to calibrate against) |
| `effects.py` | Every animation as a function of time and LED position, plus the between-game themes |
| `drivers/` | Twinkly, WLED, Nanoleaf, Hue, Govee and the on-screen preview |
| `discovery.py` | Finds lights on your network |
| `server.py`, `web/` | The phone page and the setup wizard |

## Following the game

Supported: **NFL, college football (FBS), NHL, NBA, MLB** and soccer (**Premier League, MLS, LaLiga,
Bundesliga, Serie A, Ligue 1, Champions League**).

The engine polls ESPN's scoreboard for every league you follow: every 10 seconds normally, and every
3 seconds while one of your games is being played.

- **When the lights come on:** a game "starts" for the lights an hour before kickoff (you can change
  this). Your lights switch to soft stripes in your team's colours.
- **Two games at once:** if two of your teams play at the same time, the team higher in your list wins.
- **Opponent scores:** these get the same effect in the *opponent's* colours, a bit shorter. You can
  turn this off in setup.
- **When the game ends:**
  - **Win:** a two-minute victory show. After that your between-games theme comes on if you picked
    one; if not, the lights stay in team colours for a couple of hours.
  - **Loss (or a draw):** the lights fade out and go straight back to normal.
- **"Lights off for this game":** turns them off for the rest of that game only.

Scores are detected by watching the score itself change, not by parsing commentary. Each sport
decides what a change means:

- **Football (NFL and college):** the size of the jump says what happened. 6+ is a touchdown, 3 a field
  goal, 2 a two-point conversion or safety, 1 an extra point.
- **Hockey and soccer:** every change is a goal.
- **Basketball:** scores come too often to celebrate every basket, so only these count:
  - your team **taking the lead**;
  - a **run** of 8+ unanswered points (once per run);
  - a **buzzer-beater** (you score as the clock runs out).

  Plus the tip-off and the win.
- **Baseball:** every **run**. A **home run** gets a bigger effect, and a **grand slam** the biggest.
  It's a home run if ESPN's last-play text says so; if the play-by-play arrives before the effect plays,
  it can still upgrade a run to a home run.

## The hard part: matching your TV

Your TV is behind the real game: a few seconds on an antenna, up to a minute on some streaming apps.
ESPN's scoreboard is behind the real game too, by a different amount. If the lights fired when ESPN
updated, they would spoil goals on slow streams and be late on antennas.

So the engine works out **when the play really happened**, then adds **your TV delay**:

```mermaid
sequenceDiagram
    participant Field as The real game
    participant ESPN as ESPN scoreboard
    participant App as GamedayLights
    participant TV as Your TV
    Field->>Field: Goal! (time T)
    Field-->>ESPN: score updates about feed_lag s later
    ESPN-->>App: seen on the next poll
    Note over App: T ≈ seen − feed_lag<br/>schedule at T + delay
    Field-->>TV: shows on your screen at T + delay
    App->>TV: lights fire at the same moment
```

### Step 1: a first estimate

When a poll shows the score changed at time `now`:

```
show_at = now − feed_lag + delay
```

`feed_lag` is how far ESPN's scoreboard usually trails the real play (it starts at 8 s and is learned,
see step 2). `delay` is your TV delay.

### Step 2: refining from the play-by-play

A minute or two later ESPN posts the play itself, with a **wallclock**: the real time it happened. When
it appears, the engine:

1. Moves the effect to the exact time (if it hasn't played yet):
   `wallclock + after_play + delay`. `after_play` is how long after that timestamp the score becomes
   visible on TV:
   - **Football** timestamps the snap: 6 s for a touchdown, 4 s for a field goal, 3 s for an extra
     point, 5 s for a two-point play.
   - **Hockey and soccer** timestamp the goal itself: 0 s.
   - **Basketball:** 1 s.
   - **Baseball** timestamps the pitch: about 4 s for a home run, 5 s for other runs.
2. Learns `feed_lag` from how late the scoreboard was this time, averaged with what it knew before.
   It only learns from 0–20 s gaps: a longer one means a replay review held the score up, which says
   nothing about normal lag.

### Step 3: calibrating your delay with a tap

On the game page there's a big green button. You tap it the instant you see the matching moment on TV:

| Sport | Button | Matched to |
|---|---|---|
| Football | **Snap!** | Snaps |
| Hockey | **Puck drop!** | Faceoffs |
| Basketball | **Basket!** | Any basket, either team |
| Baseball | **Pitch!** | Pitches |
| Soccer | **Kick-off!** | The kick-off of each half |

1. You tap the button. The app notes the time.
2. It waits until ESPN has posted plays from after your tap (up to 4 minutes).
3. It looks at those plays from the 3 minutes before your tap, and picks the one whose gap to your
   tap is closest to your current delay.
4. Your delay becomes `tap time − that play's wallclock`, to the second.

Each league keeps its own delay, so a hockey channel and a football stream can differ. Two or three
taps are enough.

- **Frequent plays** (faceoffs, baskets, pitches) can come every 20 seconds or so. The clearest ones to
  tap have a gap before them: the first one after a stoppage, or the start of a period.
- **Soccer** only has two plays the app can match to per match. ESPN only timestamps key events, so the
  kick-off of each half is the one that works.

### Other ways to set it

- **Preset:** setup asks how you watch (antenna, cable, live TV app, streaming) and starts from a
  typical delay for that.
- **Clock slider:** during play, drag until the game clock on the page matches the one on your TV.
- **"I just saw the score on TV!":** tap it when a score appears. If you've calibrated with taps
  recently, this fine-tunes `feed_lag`; if not, it sets the delay directly.

## Drawing the effects

Every addressable light is treated as a list of LEDs, each with a **height** `y` (0 at the bottom,
1 at the top) and an **angle** `a` (0–1 around the tree). Every animation is a function of the time and
those two numbers, so the same touchdown works on any device:

- A **Twinkly** tree uses the 3D shape you mapped in the Twinkly app.
- A string **wound round a tree** is laid out as a spiral.
- A **straight WLED strip** gets `y` = position along the strip, so "fill the tree from the bottom"
  becomes "fill along the roofline".

**During the game** the lights show two stripes of your team's accent colour spiralling slowly up
through the base colour, with occasional soft glints. There are no black gaps or hard sparkles,
because that read as blinky. For colours that mix well (gold and gold) the stripes blend smoothly; for
colours that don't (blue and red would make pink) they fade gently through dark instead.

**Team colours** come from ESPN, brightened for LEDs: dark navy looks like nothing on an LED. A few
teams have hand-tuned colours in `colors.py`. Pull requests that tune more teams are welcome.

| Event | Pixel effect | Length (theirs) | Hue team lights | "Flash on scores" lights |
|---|---|---|---|---|
| Touchdown | Fill from the bottom, strobe with a white wave, settle | 15 s (12 s) | 10 flashes + sparkle | 4 flashes |
| Field goal | 3 pulses shooting up like a kick | 6 s (5 s) | 4 flashes | 2 flashes |
| Extra point | Gentle pulse | 2.5 s (2 s) | 2 flashes | – |
| Two-point / safety | Pulse | 4 s (3 s) | 3 flashes | 2 flashes |
| Kickoff / puck drop / tip-off / first pitch | Ball climbs the tree, burst, spinning stripes | 10 s | 7 flashes | – |
| Hockey goal | Red goal lamp spins round, then a team-colour strobe | 15 s (10 s) | 10 flashes + sparkle | 4 flashes |
| Soccer goal | Touchdown burst | 15 s (10 s) | 10 flashes + sparkle | 4 flashes |
| Basketball: lead change | Field-goal pulses | 6 s (5 s) | 4 flashes | 2 flashes |
| Basketball: run | Touchdown burst | 12 s (10 s) | 8 flashes + sparkle | 4 flashes |
| Basketball: buzzer-beater | Touchdown burst | 15 s (12 s) | 10 flashes + sparkle | 4 flashes |
| Baseball: run | Field-goal pulses | 6 s (5 s) | 4 flashes | 2 flashes |
| Baseball: home run | Ball climbs the tree, then a burst | 10 s (8 s) | 10 flashes + sparkle | 4 flashes |
| Baseball: grand slam | Touchdown burst | 15 s (12 s) | 12 flashes + sparkle | 4 flashes |
| Win | Victory spiral with sparkles | 2 min | 12 flashes + sparkle | – |
| Loss | Fade out | 8 s | Dim slowly | – |

### Between games

<img src="images/themes.gif" width="250" align="right" alt="Themes">

Between games, pick one of 24 ambient themes (holiday ones for now), or shuffle them every few minutes.
A game takes over when it starts, and the theme comes back afterwards. Themes run on addressable
lights; Hue team lights can take each theme's colours too (a gradient light gets five of them, scattered
bulb by bulb on a Festavia), and other lights are left alone between games.

<br clear="right">

### Music

While a theme is on, music can take over: the [music visualizer](music.md). The audio comes either from an
AirPlay receiver (shairport-sync writes the raw audio to a pipe; GamedayLights reads it) or from the
phone's microphone (the game page analyses it in the browser and sends only levels). Either way the music
is split into eight frequency bands, bass to treble, each scaled to its own recent range so the highs move
as much as the bass, plus a beat from sudden jumps in the bass. Levels are smoothed (up in about 60 ms,
down over 350 ms, and a calmer half-second version for the smooth styles) so nothing flickers. The AirPlay
receiver also passes on the album cover, and its most striking colours become the visualizer's.

## Driving the lights

Before taking over a device, GamedayLights saves how it was. Afterwards it puts it back exactly. The saved
state is written to `data/state.json`, so a crash or restart mid-game still restores your lights
properly.

| Device | How it's driven | What's saved and restored |
|---|---|---|
| **Twinkly** | Logs in to the local API, switches to realtime mode, streams frames over UDP port 7777 (protocol v1, v2 or v3 depending on firmware; RGB or RGBW) | The mode it was in (movie, playlist, effect, off ...) |
| **WLED** | Realtime UDP on port 21324 (DNRGB, or DRGBW for RGBW strips). Each packet says "go back to normal after 2 s without data", so a crash never leaves the strip stuck | On/off and brightness |
| **Philips Hue** | Bridge CLIP v2 API. Each light gets a role: **team colours** (gradients on gradient lights, flashes and sparkle on scores) or **flash on scores** (left alone except a quick flash if it's on) | On/off, brightness, colour or colour temperature, gradient and effect of each team light; flash lights are restored right after each flash |
| **Nanoleaf** (Shapes, Canvas, Elements, Lines, Light Panels) | Local OpenAPI: switches to external control and streams frames over UDP port 60222, one colour per panel; panel positions give the layout | On/off, brightness and the selected effect |
| **Govee** (LAN Control) | JSON commands over UDP: scan on 4001, replies on 4002, commands to 4003. One colour per device, with the same **team colours** / **flash on scores** roles as Hue | On/off, brightness and colour or colour temperature |
| **Home Assistant** (any light it controls: Zigbee, Z-Wave, Matter ...) | REST API: `light.turn_on` / `turn_off`. In the add-on it uses the Supervisor's token; elsewhere a long-lived access token. Same **team colours** / **flash on scores** roles as Hue, with simple colour swaps and a slow pulse, since commands go through the Zigbee/Z-Wave radio | On/off, brightness and colour in the light's own colour mode (hs, xy, rgb/rgbw/rgbww or colour temperature) |
| **Preview** | Drawn in the web page | Nothing to restore |

Twinkly, WLED and Nanoleaf get frames at 20 per second. Hue, Govee and Home Assistant lights get a
handful of commands per effect, because they're rate-limited.

## Setup

<p>
  <img src="images/setup-lights.png" width="250" alt="Lights step">
  <img src="images/setup-teams.png" width="250" alt="Teams step">
  <img src="images/setup-delay.png" width="250" alt="Delay step">
</p>

*The lights screenshot shows example devices.*

1. **Lights.** The app scans your network:
   - Twinkly devices answer a UDP broadcast on port 5555.
   - WLED, Nanoleaf and Hue bridges are found with mDNS (`_wled._tcp`, `_nanoleafapi._tcp`, `_hue._tcp`).
   - Govee devices answer a multicast scan. This only works once **LAN Control** is switched on for
     the device in the Govee app.
   - Hue bridges are also looked up through Philips' `discovery.meethue.com`, which works even when
     the bridge is on another subnet.
   - Home Assistant is found with mDNS (`_home-assistant._tcp`); inside the add-on, it's the one it runs in.

   Anything not found can be added by IP. Some devices need pairing:
   - **Hue bridge:** press its link button, then tap **Pair**.
   - **Nanoleaf:** hold the power button for 5–7 seconds until the lights flash, then tap **Pair**.
   - **Home Assistant** (outside the add-on): paste a long-lived access token from your HA profile.

   Then give each Hue light, Home Assistant light and Govee device a role. **Test** and **Blink** show you which light is
   which.
2. **Teams.** Pick a league from the list, then tap teams; there's a search box for big leagues like
   college football. You can mix leagues; the order sets priority.
3. **TV delay.** Pick how you watch.

Everything is saved as you go; reopen **Settings** any time.

<img src="images/game-page.png" width="250" align="right" alt="Game page">

The **game page** shows the score, the calibration buttons, the delay slider, your teams, the theme
picker and test buttons for every effect. With a preview device it also draws the virtual tree live, so
you can try everything without any lights.

<br clear="right">

## Your data

- Everything lives in `data/` (or `$GAMEDAYLIGHTS_DATA`):
  - `config.json`: your choices, including the Hue and Nanoleaf keys. Written readable only by you.
  - `state.json`: learned delays and lights saved mid-game.
- The browser never receives those keys.
- The web page has **no login**. Run it on your home network, not exposed to the internet.
- The only outside services contacted are ESPN (scores, team logos) and Philips' bridge lookup during
  setup.

## Limits and honesty

- ESPN's API is **unofficial and undocumented**. It has been stable for years, but it can change
  without notice.
- Scores reach ESPN some seconds after the real play. If your TV delay is shorter than that (antenna,
  sometimes cable), a score can't fire *before* you see it; it fires as soon as ESPN has it.
- The timing model was tuned on real NFL games. Every other league uses the same model and has been
  checked against ESPN's recorded data, but not yet against a live broadcast. In particular:
  - **Baseball home runs:** recognising one as it happens depends on ESPN's last-play text. Otherwise
    it may show as a plain run.
  - **Basketball buzzer-beaters:** these rely on catching the clock at zero in the same poll.
  - **Soccer:** calibration has only two kick-offs per match to match against.

  Reports are welcome.
- Govee and Nanoleaf support follows their published local APIs but hasn't been tried on every model.
  Govee shows one colour per device (no per-segment control).
- Govee needs UDP port 4002 free on the machine running GamedayLights.
- Discovery uses broadcast and multicast, which only reach your own network segment. In Docker that
  needs `network_mode: host`.

## Extending it

**A new league** is a subclass of `League` in `gamedaylights/leagues/__init__.py`. It needs:
- the ESPN path (e.g. `basketball/wnba`);
- `classify()`: what a score change means. Or, for anything more than "each score is an event",
  `detect(prev, game, memo)`. That returns `(side, kind, delta)` events and has a per-game `memo` for
  running state; it's how basketball finds lead changes and runs. `refine(kind, play, delta)` can
  upgrade an event once its play-by-play arrives (how baseball spots home runs);
- an `events` table: which effect each event plays;
- `after_play`: when each kind of score becomes visible on TV;
- `is_tap_play()`: which plays a calibration tap should match.

**A new light type** is a `PixelDriver` (stream frames) or `SceneDriver` (send colour commands) in
`gamedaylights/drivers/`, with `start`, `take_over`, `release` and `send` (pixels) or `team` / `effect`
(scenes). Register it in `drivers/__init__.py` and, if it can be discovered, add a finder in
`discovery.py`.

Run the tests with `python3 -m unittest discover -s tests`. They include a scripted game that checks
the timing end to end.
