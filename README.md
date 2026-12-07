# GamedayLights

**Your lights celebrate when your team scores, at the moment you see it on your TV.**

<p align="center">
  <img src="docs/images/touchdown.gif" width="250" alt="Touchdown">
  <img src="docs/images/goal.gif" width="250" alt="Hockey goal">
  <img src="docs/images/themes.gif" width="250" alt="Between-game themes">
</p>

Touchdowns and goals set off a celebration in your team's colours. While the game is on, soft
team-colour stripes run on your lights. Between games, pick an ambient theme.

- **Timed to your TV, not the live feed.** Lights fire when the score is on *your* screen, never before.
  Tap **Snap!** or **Puck drop!** a couple of times during a game and the app matches your taps to the
  play-by-play, setting your TV delay to the second.
- **Lights:** Twinkly, WLED, Philips Hue (gradient lights included), plus an on-screen virtual tree to
  try it without any hardware.
- **Leagues:** NFL and NHL so far.
- **Puts everything back:** every light returns exactly to how it was after the game, even after a
  restart.
- **Simple to run:** set up from your phone; no dependencies (Python standard library only); runs in
  Docker or straight from Python.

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

1. **Lights:** add what the scan finds (or type an IP). Pair a Hue bridge with its button, then choose
   which lights show team colours and which just flash on scores.
2. **Teams:** pick any mix of NFL and NHL teams. Order sets priority when two play at once.
3. **How you watch:** antenna, cable, live TV app or streaming sets a starting delay. Fine-tune it with a
   couple of taps during your first game.

### Commands

```sh
python3 -m gamedaylights            # run (web page on $PORT, default 8080)
python3 -m gamedaylights discover   # list lights found on the network
python3 -m gamedaylights test nfl:td   # play one effect on your configured lights (also nfl:fg, nhl:goal, ...)
```

Settings are stored in `./data` (or `$GAMEDAYLIGHTS_DATA`), including your Hue key, so keep that folder
private. The web page has no login: run it on your home network only.

## Contributing

Ideas, bug reports and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).
Especially welcome:
- more leagues (NBA, MLB, college football and soccer are next);
- more light types (Govee, Nanoleaf);
- hand-tuned team colours.

## Disclaimer

Scores come from ESPN's public but **unofficial, undocumented** API. It can change or stop working
without notice. This project isn't affiliated with or endorsed by ESPN, any league or team, Twinkly,
WLED or Signify (Philips Hue). Team names and logos belong to their owners; logos are loaded from ESPN
at runtime and aren't included in this repository.

## Licence

[MIT](LICENSE)
