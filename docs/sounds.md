# Sounds: a goal horn with the lights

GamedayLights can play a sound with the lights: a goal horn on a touchdown, a whistle on a flag, a fanfare
when you win, or your team's own song. It plays on Sonos speakers, or on any speaker Home Assistant can
play to (Google / Nest, HomePod, Echo and so on). On a Sonos it plays over whatever is on (the TV, music),
which dips for a moment and then carries on.

Sounds are **off** until you turn them on.

## Sonos

1. Settings (the gear) › **Lights**: your Sonos speakers are listed under what was found. **Add** the one
   in the room with the TV (for a home theatre, the soundbar).
2. On its card, tick **Play sounds on game day** and tap **Play a test sound**. Within a few seconds it
   says **Playing on ...**, or what went wrong (see below).
3. Pick which sound goes with which moment: **More** › **Sounds**. You can upload your own clips there too
   (mp3, m4a or wav, a few seconds long).

Works with **S2** Sonos speakers that play on their own: Arc, Beam, Ray, Era, One, Five, Move, Roam,
Play:5 (gen 2) and so on. S1 speakers, Subs and the surrounds of a home theatre can't play sounds and
aren't listed.

## Home Assistant speakers

Add Home Assistant on the Lights tab (see the main README), then tick the speakers under **Speakers for
sounds** on its card. Speakers marked **Plays over the TV** dip what's on; the others stop what's playing
for the sound.

## How it works (and why it can fail)

The speaker doesn't get the sound from GamedayLights directly: GamedayLights tells the speaker an address
and the speaker **downloads** the sound from it, from this machine on port 8080 (8471 for the Home
Assistant add-on). So two things have to work:

- GamedayLights reaches the speaker (Sonos: port 1443 on the speaker).
- The speaker reaches GamedayLights.

The address is worked out automatically: this machine's address on the speaker's network. It's shown
under **More** › **Sounds** as **This server's address**; leave it blank unless the test says otherwise.

## Troubleshooting

The test sound on a Sonos card tells you what's wrong, and so does the log (Docker: `docker logs
gamedaylights`; Home Assistant: the add-on's **Log** tab). Every sound is logged, played or not.

| The test (or the log) says | What to do |
| --- | --- |
| **can't reach the Sonos at ...** | The speaker is off, has a new address (scan again and re-add it), or is on another network / VLAN GamedayLights can't reach. |
| **... didn't fetch the sound from http://...** | The speaker can't reach GamedayLights at that address. Check the address is this machine's real network address (not a VPN or Docker address like 100.x or 172.x), that a firewall on this machine allows the port, and that the speaker's network can reach this machine. If the automatic address is wrong, type the right one in. |
| **the speaker refused (...)** | The speaker turned the sound down; the code in brackets says why. Usually an uploaded file it can't play: try an mp3. |
| **sound: off** | Tick **Play sounds** (on the Sonos card or under More › Sounds). |
| **sound: none picked for ...** | That moment is set to **No sound** under More › Sounds. |
| Nothing at all when a team scores | Sounds only play with a scoring effect, and only for moments that have a sound (an extra point is quiet; the touchdown just had one). Use the buttons under **Try it on the lights** on the game page to try a touchdown. |

Docker: run with `network_mode: host` (as in the compose file), or the speakers can't be found and can't
fetch the sounds.
