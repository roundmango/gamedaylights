# Changelog

Downloads and Docker tags for each version are on the [releases page](https://github.com/roundmango/gamedaylights/releases).

## Unreleased

- **Dance to music**: a button on the game page listens through your phone's microphone and turns the
  tree into a music visualizer: a spectrum analyser with bass to treble round the tree, bars rising with the
  music, peak dots, and a glow on each beat. Only sound levels are sent to the lights; nothing is recorded.
  Needs the page over https (browsers only allow the microphone there) and a look picked; a game always takes over.
- **Visualizer from AirPlay, no microphone**: run an AirPlay receiver (shairport-sync, "pipe" output with
  `output_format = "S16_LE"; output_rate = 44100;`) and set `AIRPLAY_PIPE` to its pipe. Play music to it along with your speakers and AirPlay keeps them in step, so
  the tree shows the actual song. `AIRPLAY_OFFSET` (seconds) delays the lights if they run early.

## 0.5.0: New logo and a nicer game page

- **New logo**: lights draped over a TV that's celebrating. Used for the browser tab, the page header,
  the desktop apps' icons and the Home Assistant add-on.
- **Add to your home screen**: the page has a proper icon and opens full screen, like an app
  (iPhone: Share, Add to Home Screen).
- **Restyled game page**: a scoreboard card with both teams' logos and the score, a big Snap! button,
  "I saw the score" next to a compact delay control, and the clock slider tucked under
  "Fine-tune with the game clock". Warm amber buttons.
- A gear icon opens Settings; an X closes it.

## 0.4.2: Smooth fades

- Lights **fade back** after an effect, a style preview or a device test, instead of jumping straight
  back to team colours or the theme. Theme shuffle and the theme demo fade from one style to the next.
- Starting a game while a theme is on no longer flashes the tree back to its own mode for a moment.
- Hue and Home Assistant lights blend back to team colours more slowly after an effect.

## 0.4.1: WNBA, more soccer, pause when you're away, settings page

- **More soccer:** Eredivisie, Primeira Liga, Scottish Premiership, Belgian Pro League, Süper Lig,
  Championship, Liga MX, Brasileirão, Argentina's Liga Profesional, Europa League, Conference League, and
  cups (FA Cup, Carabao Cup, Copa del Rey, DFB-Pokal, U.S. Open Cup).
- **WNBA**, with the same basketball rules as the NBA: lead changes, big runs and buzzer-beaters, not every
  basket.
- **Skip a game or pause everything** from the phone page, for when you're away or not watching: skip the
  next game, or pause for 1 day, 3 days, a week, or until you turn it back on. While paused, the app
  leaves every light alone, themes included.
- Once set up, the setup page becomes **Settings**: tabs for Lights, Teams, TV delay and More, and one
  **Done** button. "Change teams" goes straight to your teams.
- Stopping the app (Docker, the Home Assistant add-on, Ctrl-C) now puts every light back before it exits.
- Test buttons no longer make the tree blink back to its own mode for a second while a theme is on.

## 0.4.0: Home Assistant lights

- **Any light Home Assistant controls** can now celebrate: Zigbee (ZHA or Zigbee2MQTT), Z-Wave, Matter,
  LIFX and anything else with a light entity. No Hue bridge needed.
  - **In the add-on** it's found automatically and needs no token: add **Home Assistant (this one)** in
    the lights step. After updating, the add-on asks for Home Assistant API access; that's what lets it
    control your lights.
  - **Docker, desktop apps, Python:** it's found on your network (or add `homeassistant.local:8123`);
    paste a long-lived access token from your Home Assistant profile.
- Each light gets a role, grouped by area: **Team colours** or **Flash on scores**. **Blink** shows which
  light is which.
- Lights go back exactly how they were afterwards: on/off, brightness and colour in their own colour mode.
- Commands go through Home Assistant and the Zigbee/Z-Wave radio, so these lights get colour swaps and
  flashes, not animations.

## 0.3.0: Per-team settings, international soccer

Ideas from the first users.

- **Per-team settings** (in setup, under each team):
  - **Whole game or wins only.** A wins-only team leaves your lights or theme alone during the game and
    just celebrates if they win.
  - **Full or 10-second** win celebration.
  - **Which lights** each team uses.
  - **How you watch them:** each team can have its own TV delay (antenna for one, a stream for another).
    Calibration taps tune the delay of the team that's playing.
- **International soccer:** men's and women's World Cups and qualifying (Concacaf, UEFA, CONMEBOL), Euros
  and Women's Euros, Copa América, Gold Cup and W Gold Cup, Concacaf and UEFA Nations Leagues, Olympics,
  friendlies. Also **NWSL**.
- **Penalty-shootout wins** count as wins.
- Tip: for your lights to go back to how they were between games, pick no theme.

## 0.2.0: More leagues, more lights, more ways to run it

- **Leagues:** college football (FBS, with team search); NBA (lead changes, 8-0 runs and buzzer-beaters,
  not every basket); MLB (runs, home runs, grand slams); soccer (Premier League, MLS, LaLiga, Bundesliga,
  Serie A, Ligue 1, Champions League).
- Each sport has its own calibration tap: **Snap!**, **Puck drop!**, **Basket!**, **Pitch!** or **Kick-off!**
- **Lights:** Nanoleaf (per-panel effects) and Govee (LAN Control).
- **Home Assistant add-on**, and **Windows and Mac tray apps**.
- Docker images for amd64, arm64 and armv7.

## 0.1.0: First release

- Lights: Twinkly, WLED, Philips Hue (team-colour and flash-on-score roles, gradients), on-screen
  virtual tree.
- Leagues: NFL, NHL.
- Effects timed to your TV: pick how you watch, then tap during a game to calibrate to the second.
- Phone setup with network discovery and Hue pairing. Every light is restored exactly after the game.
