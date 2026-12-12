# Plex: match what you're watching

When you play a movie or a TV show on your Plex server, GamedayLights lights the tree in the colours of its
poster, and puts your theme back when you stop.

## Set it up

Settings (the gear) › **More** › **Plex: match what you're watching**:

1. **Plex server address**, e.g. `http://192.168.1.20:32400`. In Docker on the same network as a Plex
   container, its name works too: `http://plex:32400`.
2. **Plex token**: your `X-Plex-Token` ([how to find it](https://support.plex.tv/articles/204059436-finding-an-authentication-token-x-plex-token/)).
   It's kept in `config.json` in the data folder and never sent back to the browser.
3. Tick **Match what I'm watching**. The card then shows *Now matching: (title)* with the colours it picked.

## Who counts

Only the Plex server's owner (Plex user id `1`) by default, so friends streaming from your server don't
change your lights. Add other Plex users by id or name under **Who counts as you**.

To react to one TV only (say the living room, not the bedroom), list it under **Only these players**: a
hostname (looked up each time, e.g. `living-room.local`), an IP address, the player's name in Plex, or its
machine id. While you're watching, the players you're playing on are listed there to tick. Empty means any
player. Matching by address works for any app that plays from Plex (Plex itself, Infuse ...), which helps
when several TVs share a name like "Apple TV".

## What it does

- Checks what's playing every 10 seconds (every 3 while you're watching). Movies and episodes count
  (music doesn't).
- **Paused: intermission.** While you're paused, a bright warm gold ribbon winds up the tree (soft edges,
  one turn about every 5 seconds) over the poster colours turned right down, with a strong warm glow at
  the top. Press play and it
  dissolves back into the drift. Both changes cross-fade over about 3 seconds. Hue lights stay as they are.
- Takes the poster (for an episode, the show's poster; if there's none, the background art) at a small
  size from Plex, as a PNG, so no image library is needed.
- Picks up to five colours: near-black, grey and white are left out, the poster's main hues are kept (the
  biggest first, and it covers most of the tree), and dark colours are lifted so the LEDs show them. A
  poster with only one or two hues gets nearby shades; a black and white one gets soft warm and cool whites.
- Shows them in one calm look: the colours blended into each other, drifting slowly round and up the
  tree, with a soft swell of brightness rolling up just as slowly. The mood only sets the pace: once round
  in 30 s for warm posters (reds, oranges, yellows), 55 s for cool or dark ones, 40 s otherwise. No flicker,
  no twinkling, never dark; it cross-fades in, between titles and out over about 6 seconds.
- Hue lights follow it when **Hue lights match the theme** is on (colours only: on/off and brightness stay
  as you set them).
- When nothing of yours has played for 30 seconds, it fades back to your theme (or lets the lights go if
  no theme is set).

## Who wins

1. **A game.** Game lights win, as they do over themes; the poster look comes back after the game if
   you're still watching.
2. **AirPlay music** dances over the poster look (in the album's colours), like it does over a theme, and
   Hue lights in the music party stay with the music.
3. **Plex**, then your **theme**.

Pausing the lights from the game page (away from home) pauses this too.
