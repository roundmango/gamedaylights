# Music: your lights as a visualizer

Between games, GamedayLights can turn your lights into a music visualizer. Pick a look on the game page
first (the visualizer takes over from it while music plays and hands back when it stops). A game always
comes first: if one starts, the lights go to the game.

There are two ways to feed it the music:

| | What you need | Good for |
|---|---|---|
| **AirPlay** (best) | An AirPlay receiver next to GamedayLights (free software, below) | Music you play from an iPhone, iPad or Mac. The tree follows the actual song, with no room noise, and takes its colours from the album cover. |
| **Phone microphone** | Nothing; the game page over **https** | Anything you can hear: TV audio, a record player, a party |

Your speakers' own audio can't be used directly: Sonos, HomePod and the like don't share what they're
playing over the network.

## Styles

Pick one under **Between games › With music** on the game page:

- **Glow (smooth):** the colours drift slowly round and up; the bottom breathes with the bass, the top with
  the highs, a soft swell on each beat. The default.
- **Colour waves (smooth):** bands of colour flow up, faster when the music is busier; each beat sends a
  wide, gentle wave of light up through them.
- **Spectrum:** bass to treble round the tree, each band a bar rising with the music.
- **Level meter:** the whole tree fills from the bottom, green to yellow to red.
- **Beat rings:** each beat sends a ring of light up the tree.
- **Glitter:** the highs set off sparkles over a glow from the bass.
- **Rainbow swirl:** a rainbow (or the album's colours) spinning faster with louder music.
- **Your look, dancing:** the theme you picked, its brightness following the music.

The smooth styles suit a room you're sitting in; the others are for a party. Addressable lights (Twinkly,
WLED, Nanoleaf, the on-screen preview) show the styles.

**Hue lights join in:** choose **Team lights** or **Team + flash lights (ones that are on)**. Hue can't
change 20 times a second the way the tree can, so they do the smooth version: about once a second they fade
to the music's colours, brighter with louder music, the colours slowly moving round. Lamps that are off
stay off, and everything goes back to how it was when the music stops. The Hue bridge's brightness slider
(Settings › Lights) caps how bright they get.

## AirPlay

An AirPlay receiver, [shairport-sync](https://github.com/mikebrady/shairport-sync), appears on your
phone as another speaker, called **Tree**. Play to it *together with* your real speakers (tick both in the
AirPlay menu): AirPlay keeps every speaker in a group in step, so the lights follow what you hear. The
receiver plays nothing itself; it hands the audio and the track info (title, artist, cover) to GamedayLights.

### With this repository's compose file

```sh
mkdir -p data/airplay
mkfifo data/airplay/audio data/airplay/metadata
docker compose --profile airplay up -d
```

That starts the receiver with [airplay/shairport-sync.conf](../airplay/shairport-sync.conf) (rename the
speaker there) next to GamedayLights, which is already set up to read `data/airplay/audio`.

### Your own setup

Run shairport-sync (AirPlay 2 build, on the host network) with the **pipe** output:

```
general = { name = "Tree"; output_backend = "pipe"; ignore_volume_control = "yes"; };
pipe = { name = "/pipe/audio"; output_format = "S16_LE"; output_rate = 44100; };
metadata = { enabled = "yes"; include_cover_art = "yes"; pipe_name = "/pipe/metadata"; };
```

Create the two pipes (`mkfifo audio metadata`) in a folder both containers can see, and point GamedayLights
at the audio one with the `AIRPLAY_PIPE` environment variable (the metadata pipe is found next to it, or set
`AIRPLAY_METADATA`). The format line matters: GamedayLights reads 16-bit stereo at 44.1 kHz, and newer
shairport-sync versions default to 32-bit, 48 kHz (the visualizer then looks like static).

### If it doesn't connect

- **"Tree" isn't in the AirPlay menu:** your phone and the receiver are on different networks (VLANs) and
  mDNS isn't forwarded between them. Turn on your router's mDNS reflector / multicast DNS for both.
- **It's listed but fails to connect:** a firewall is in the way. The receiver needs TCP 7000, UDP 319-320
  (timing), and TCP and UDP 32768-60999 (audio) open from your phones' network, and the receiver must be
  able to send UDP back to the phone.
- **The lights run early or late:** set `AIRPLAY_OFFSET` to delay them, in seconds (e.g. `0.3`).

### Album colours

With **Colours from the album cover** on, the visualizer (and Hue lights that join in) uses each song's
cover: its most striking colours, made vivid enough for LEDs. A cover with just one or two colours gets
shades of them rather than the same colour repeated. Reading the cover needs the Pillow library, which the
Docker image includes; without it the usual colours are used.

## Phone microphone

Tap **Dance to music** on the game page and allow the microphone; keep the page open near the speaker.
Only sound levels go to your lights; nothing is recorded. Browsers only allow the microphone on **https**
pages, so open the game page over https: for example with `tailscale serve`, or behind a reverse proxy with
a certificate your phone trusts.
