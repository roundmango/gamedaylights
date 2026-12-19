# Changelog

Downloads and Docker tags for each version are on the [releases page](https://github.com/roundmango/gamedaylights/releases).

## Unreleased

- **A brightness slider for each theme** on the Game page, under the theme buttons. It sets the look that's on the lights
  now, and each theme remembers its own (the Plex poster looks share one). Game effects always play at full brightness.
- **Steadier delay calibration:** the delay is the middle of your last 3 taps, a tap far off your recent ones is
  ignored (two taps in a row that agree are taken as a real change), and football taps never match timeouts or the
  two-minute warning.
- **I saw the score** works after either team scores.

## 0.7.1: Settings page fixes

- The **Sounds** and **Plex** cards in Settings › More show their titles again.
- The Plex token and API key boxes match the other boxes (they were plain white).
- Each sound's picker and ▶ button stay on one line.
- The Sonos test result gets a line of its own under the button.
- The Plex card points to the Plex guide for the Home Assistant setup.

## 0.7.0: Plex, your other apps, and Sonos sounds that work

- **Plex: match what you're watching** ([Plex guide](docs/plex.md)). Play a movie or show on your Plex
  server and the tree takes the colours of its poster (an episode uses its show's poster): blended into
  each other and drifting slowly round the tree, a little quicker for warm posters and slower for cool or
  dark ones, never flickering, with slow cross-fades in and out. Hue lights that follow the theme follow
  the poster too. Stop (or after 30 s with nothing playing) and your theme comes back. A game still wins.
  - **Intermission** while you're paused: a bright warm gold ribbon winds up the tree over the poster
    colours turned down low, with a warm glow at the top. Press play and it dissolves back.
  - **Only you:** only the server owner's playback counts unless you add other Plex users, so friends
    streaming from your server don't change your lights.
  - **Only the TVs you choose:** react to one TV (say the living room, not the bedroom) by its hostname,
    address, name in Plex or machine id; the players you're watching on are listed to tick. Matching by
    address works for any app that plays from Plex (Plex, Infuse ...).
  - **End credits** for your automations: the status says when the end credits are on (from Plex's
    credits markers, or an estimate), with the position and runtime, e.g. to bring the room lights up.
- **Other apps (Netflix, Prime Video, Disney+ ...) through Home Assistant.** Home Assistant tells the tree
  what an Apple TV (or any media player) is playing, and the tree finds that title's poster on TMDB
  (through your Seerr / Overseerr / Jellyseerr, or a free TMDB key). Apps that don't share titles get their
  own colours (Netflix reds, Prime Video blues ...). Copy-paste setup in the [Plex guide](docs/plex.md).
- **Sonos sounds that tell you what's wrong** ([sounds guide](docs/sounds.md)). **Play a test sound** on
  a Sonos card now waits for the speaker and says whether it played, can't be reached, refused, or
  couldn't fetch the sound (and from which address). The Sonos card has its own **Play sounds** switch
  (sounds are off until you turn them on, and that switch used to be on another tab).
  - The address the speakers fetch sounds from is worked out automatically. It used to stay blank when
    the setup page was opened through Home Assistant or by a name, so nothing played.
  - Scans list Sonos speakers by name and leave out the ones that can't play sounds (S1 speakers, Subs,
    the surrounds of a home theatre).
  - Every sound is logged, and so is the reason one is skipped (sounds off, no sound picked, file gone).

## 0.6.0: Music visualizer, sounds, and more Hue

- **Music visualizer** between games ([music guide](docs/music.md)):
  - **From AirPlay:** run the free shairport-sync receiver next to GamedayLights (the compose file has it
    as an option) and it shows up as a speaker called "Tree". Play to it along with your real speakers and
    the tree follows the actual song, in step.
  - **Colours from the album cover:** each song's cover sets the colours, and the game page shows what's
    playing.
  - **From your phone's microphone:** **Dance to music** on the game page (over https), for TV audio or
    anything else you can hear.
  - **Eight styles:** Glow and Colour waves (smooth), Spectrum, Level meter, Beat rings, Glitter, Rainbow
    swirl, and Your look, dancing.
  - **Hue lights join in:** team lights, or team lights plus the flash-on-score lights that are on. They
    fade slowly to the music's colours, and go back to how they were when it stops.
- **Sounds** (off by default; Settings › Sounds):
  - Sonos speakers play a sound with each effect, over whatever's on: a goal horn, whistle, fanfare,
    crowd and more (built in), or your own uploads.
  - Pick sounds per team: your team's own touchdown song, for example.
  - Speakers in Home Assistant (Google Cast, HomePod, Echo and more) work too, playing over the TV where
    they support it.
- **Hue:**
  - Team lights can **match the tree's theme** between games. Each theme has a Hue look, with Festavia
    colours scattered bulb by bulb.
  - A **TV backlight** role for a lightstrip behind the TV: the full celebration on scores. If a
    **Hue Sync Box** is syncing it, the box pauses syncing for the celebration and then carries on (big
    scores and wins, or every score).
  - A **brightness slider** caps how bright games, scores and the music make Hue lights.
- **Football:** optional penalty-flag (yellow) and coach's-challenge (red) effects.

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
