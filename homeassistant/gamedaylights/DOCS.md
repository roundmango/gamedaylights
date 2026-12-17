# GamedayLights

Your lights celebrate when your team scores, at the moment you see it on your TV.

## Setup

1. Start the add-on and open **Game-day lights** in the sidebar.
2. Follow the setup: add the lights it finds, pick your teams, pick how you watch.
3. On your phone, open `http://<your Home Assistant address>:8471` (for example
   `http://homeassistant.local:8471`). During a game, use the phone page to tap **Snap!** /
   **Puck drop!** / **Basket!** when you see it on TV: that sets the delay to the second.

The add-on uses the host network so it can find your lights and stream to them. It serves its own page
on port **8471**; make sure nothing else on the host uses that port.

**Lights paired to Home Assistant** (Zigbee/ZHA, Zigbee2MQTT, Z-Wave, Matter, or any other integration):
add **Home Assistant (this one)** in the lights step, then pick a role for each light. No token is needed
inside the add-on. These lights get team colours and flashes rather than animations, because commands
go through Home Assistant and the Zigbee/Z-Wave radio.

Settings (including the Hue/Nanoleaf keys) are stored in the add-on's private data folder and are
included in Home Assistant backups.

The lights GamedayLights controls should not be changed by Home Assistant automations during a game:
GamedayLights saves each light's state before the game and puts it back afterwards.

## Sounds and music

**Sounds** (off until you turn them on in Settings › Sounds): Sonos speakers, and speakers in Home Assistant
(Google Cast, HomePod, Echo ...), play a goal horn or your team's own song with the lights. Tick **Play
sounds** on the Sonos card and use **Play a test sound**: it says what's wrong if the speaker can't play it.
See the [sounds guide](https://github.com/roundmango/gamedaylights/blob/main/docs/sounds.md).

**Music visualizer:** between games, **Dance to music** on the game page listens through your phone's
microphone; open the page over https for that (browsers only allow the microphone on secure pages). The
AirPlay version needs a separate AirPlay receiver; see the
[music guide](https://github.com/roundmango/gamedaylights/blob/main/docs/music.md).

## Plex and your other apps

Between games the tree can take the colours of the poster of what you're watching on Plex, or on an Apple
TV through Home Assistant (Netflix, Prime Video ...): Settings › More › **Plex**. See the
[Plex guide](https://github.com/roundmango/gamedaylights/blob/main/docs/plex.md).

## More

See the [project page](https://github.com/roundmango/gamedaylights) and
[how it works](https://github.com/roundmango/gamedaylights/blob/main/docs/how-it-works.md).
