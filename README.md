<p align="center"><img src="docs/images/logo.svg" width="120" alt="GamedayLights logo"></p>

# GamedayLights

**Your lights celebrate when your team scores, at the moment you see it on your TV.**

<p align="center">
  <img src="docs/images/touchdown.gif" width="250" alt="Touchdown">
  <img src="docs/images/goal.gif" width="250" alt="Hockey goal">
  <img src="docs/images/themes.gif" width="250" alt="Between-game themes">
</p>

> **New in 0.7.0:** the tree takes the colours of **what you're watching** on Plex (and Netflix, Prime
> Video and more through Home Assistant), with an intermission while you're paused; Sonos sounds that say
> what's wrong when they don't play.
> **0.6.0:** your lights as a **music visualizer**: AirPlay music (colours from the album cover)
> or your phone's microphone, eight styles, Hue lights joining in. Plus game-day **sounds** on Sonos and
> Home Assistant speakers, Hue lights that **match your theme**, and a **TV backlight** that celebrates even
> with a Hue Sync Box.
> **0.5.0:** a new logo, a restyled game page with a live scoreboard, and add it to your phone's
> home screen like an app.
> **0.4.1:** WNBA, Eredivisie and a dozen more soccer leagues and cups; skip a game or pause
> everything when you're away.
> **0.4.0:** works with any light in Home Assistant (Zigbee, Z-Wave, Matter), no Hue bridge needed.
> **0.3.0:** per-team settings (wins only, which lights, own TV delay) and international soccer.
> [All changes →](CHANGELOG.md)

Touchdowns and goals set off a celebration in your team's colours. While the game is on, soft
team-colour stripes run on your lights. Between games, pick an ambient theme.

- **Timed to your TV, not the live feed.** Lights fire when the score is on *your* screen, never before.
  Tap **Snap!** or **Puck drop!** a couple of times during a game and the app matches your taps to the
  play-by-play, setting your TV delay to the second.
- **Lights:**
  - Twinkly, WLED, Nanoleaf, Philips Hue (gradient lights included) and Govee (LAN Control).
  - Any light in Home Assistant: Zigbee (ZHA or Zigbee2MQTT), Z-Wave, Matter and more.
  - An on-screen virtual tree, to try it without any hardware.
- **Leagues:**
  - NFL, college football, NHL, NBA, WNBA, MLB.
  - Soccer: Premier League, Championship, MLS, NWSL, LaLiga, Bundesliga, Serie A, Ligue 1, Eredivisie,
    Primeira Liga, Scottish Premiership, Belgian Pro League, Süper Lig, Liga MX, Brasileirão, Argentina's
    Liga Profesional; Champions League, Europa League, Conference League; FA Cup, Carabao Cup, Copa del Rey,
    DFB-Pokal, U.S. Open Cup.
  - International soccer: men's and women's World Cups and qualifying, Euros, Copa América, Gold Cup,
    Nations Leagues, Olympics and friendlies. Penalty-shootout wins count as wins.
- **Each sport celebrates its own way:**
  - Football: touchdowns and field goals.
  - Hockey: the goal lamp.
  - Basketball (NBA, WNBA): lead changes, big runs and buzzer-beaters (not every basket).
  - Baseball: runs, home runs and grand slams.
- **Sounds (optional, off until you turn them on):** a goal horn, whistle or fanfare on Sonos speakers or
  any speaker in Home Assistant, timed with the lights; or upload your team's own touchdown song.
  **[Sounds guide →](docs/sounds.md)**
- **Hue extras:** Hue lights can take the tree theme's colours between games, and a **TV backlight** (a
  lightstrip behind the TV) celebrates scores; with a Hue Sync Box, syncing pauses for the celebration and
  then carries on.
- **A music visualizer between games:** play music over AirPlay (the tree takes its colours from the album
  cover) or let your phone's microphone listen. Smooth styles for the living room, lively ones for a party;
  Hue lights can join in. **[Music guide →](docs/music.md)**
- **Matches what you're watching on Plex:** press play on a movie or show and the tree takes the colours
  of its poster; stop and your theme comes back. Only your own Plex account counts, not friends streaming
  from your server. **[Plex →](docs/plex.md)**
- **Set per team:** the whole game for one team, just a short win celebration for another; which lights
  each team uses; and a different TV delay for teams you watch differently (antenna for one, a stream
  for another).
- **Puts everything back:** every light returns exactly to how it was after the game, even after a
  restart.
- **Simple to run:** set up from your phone.
- **Runs almost anywhere:** Docker, a Home Assistant add-on, a Windows or Mac tray app, or plain Python
  (standard library only; Pillow is optional, for album-cover colours and the tray icon).

**[How it works →](docs/how-it-works.md)**

## Quick start

### Docker (recommended)

```sh
git clone https://github.com/roundmango/gamedaylights && cd gamedaylights
docker compose up -d
```

Or without cloning:

```sh
docker run -d --name gamedaylights --network host -v "$PWD/data:/data" --restart unless-stopped \
  ghcr.io/roundmango/gamedaylights:latest
```

Host networking is needed so the app can find your lights and stream to them.

### Home Assistant

1. Go to **Settings → Add-ons → Add-on store → ⋮ → Repositories**.
2. Add `https://github.com/roundmango/gamedaylights`.
3. Install **GamedayLights**.

It shows up in the sidebar. On your phone, open `http://homeassistant.local:8471`.

### Windows / Mac

1. Download the app from the [latest release](https://github.com/roundmango/gamedaylights/releases/latest).
2. Run it. It sits in the system tray / menu bar; choose **Open GamedayLights**.

The builds aren't code-signed yet, so the first launch needs one extra step:
- **Mac:** System Settings → Privacy & Security → **Open Anyway**.
- **Windows:** in the SmartScreen warning, **More info → Run anyway**.

Allow local network access when asked; it's needed to find your lights.

### Python 3.9+

```sh
python3 -m gamedaylights
```

Then open `http://<that machine>:8080` on your phone and follow setup.

<p>
  <img src="docs/images/setup-lights.png" width="200" alt="Lights">
  <img src="docs/images/setup-teams.png" width="200" alt="Teams">
  <img src="docs/images/setup-delay.png" width="200" alt="TV delay">
  <img src="docs/images/game-page.png" width="200" alt="Game page">
</p>

1. **Lights:** add what the scan finds, or type an IP.
   - Pair a Hue bridge with its button, or a Nanoleaf by holding its power button.
   - Choose which Hue, Govee and Home Assistant lights show team colours and which just flash on scores.
   - Home Assistant: in the add-on it's found and works without setup; elsewhere, paste a long-lived
     access token.
2. **Teams:** pick teams from any mix of leagues. Order sets priority when two play at once. Under each
   team: whole game or wins only, full or 10-second win, which lights, and how you watch that team.
3. **How you watch:** antenna, cable, live TV app or streaming sets a starting delay. Fine-tune it with a
   couple of taps during your first game (**Snap!**, **Puck drop!**, **Basket!**, **Pitch!** or
   **Kick-off!**).

### Commands

```sh
python3 -m gamedaylights            # run (web page on $PORT, default 8080)
python3 -m gamedaylights discover   # list lights found on the network
python3 -m gamedaylights test nfl:td   # play one effect on your lights (also nhl:goal, nba:run, mlb:hr, eng.1:goal ...)
python3 -m gamedaylights tray       # tray / menu-bar app (needs: pip install pystray pillow)
```

Settings are stored in `./data` (or `$GAMEDAYLIGHTS_DATA`), including your Hue and Nanoleaf keys, so keep
that folder private. The tray app uses your user app-data folder instead. The web page has no login: run it on your home network only.

## Contributing

Ideas, bug reports and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).
Especially welcome:
- more leagues and competitions;
- more light types (LIFX, Govee segment control);
- reports from real games in the newer leagues (see [limits](docs/how-it-works.md#limits-and-honesty));
- hand-tuned team colours.

## Disclaimer

Scores come from ESPN's public but **unofficial, undocumented** API. It can change or stop working
without notice. This project isn't affiliated with or endorsed by ESPN, any league or team, Twinkly,
WLED, Nanoleaf, Govee or Signify (Philips Hue). Team names and logos belong to their owners; logos are loaded from ESPN
at runtime and aren't included in this repository.

## Licence

[MIT](LICENSE)
