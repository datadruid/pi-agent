# Music: Spotify through ncspot

[ncspot](https://github.com/hrkfdn/ncspot) is a Spotify player for the terminal.
On the Pi it runs in the background as its own service, and pi-agent controls it
through ncspot's IPC socket. It needs **Spotify Premium**.

## What you get

- A `music` tool for the agent: "what's playing?", "pause", "carry on",
  "next song", "previous", "turn the music down", "shuffle".
- A `play_music` tool: "play Jungle", "play the album Rumours", "play my Detectorists
  playlist". It looks the name up with the Spotify sign-in ncspot already holds
  (your own playlists first, then Spotify search) and starts it through ncspot's
  MPRIS interface on the session D-Bus.
- Music pauses when you hold to talk and comes back once the reply is spoken.
  "Next song" asked mid-turn happens after the reply; "pause the music" keeps it paused.
- On the touchscreen, the home screen shows what's playing (tap it to play or pause),
  and Controls has a Music panel with previous, play/pause and next, plus
  **Playlists ›**, a list of your playlists to tap.

The device is touch and voice only: nothing here needs a keyboard. Liked Songs
can't be started yet (ncspot's MPRIS only opens albums, artists, tracks,
playlists and shows).

## Install (on the Pi, from the repo root)

```bash
bash scripts/install-ncspot.sh build     # ~30-60 min on a Pi 4; prints a sudo apt line if parts are missing
bash scripts/install-ncspot.sh config    # ALSA on the profile's audio device
bash scripts/install-ncspot.sh login     # one-time Spotify sign-in, see below
bash scripts/install-ncspot.sh service   # start at boot, PI_AGENT_MUSIC=ncspot in .env
```

The ready-made Linux download from the ncspot releases plays only through
PulseAudio, which Raspberry Pi OS Lite doesn't run, so the script builds an ALSA
version. Build on the Pi 4 and copy `~/.local/bin/ncspot` to the Zero 2 W (same
64-bit OS): building on the Zero would take hours and may run out of memory.

### Signing in

ncspot prints a Spotify link. Open it in a browser on any computer and log in.
The browser then tries `http://127.0.0.1:<port>/login?code=...` and fails, because
that address is the Pi. Copy the whole address and, in a second SSH window on the
Pi, run `curl '<that address>'`. ncspot then starts; quit with `q`. The sign-in is
saved in `~/.cache/ncspot/librespot/credentials.json`.

## Switching profiles

ncspot plays on the audio device in `~/.config/ncspot/config.toml`. After
`scripts/use-profile.sh touch|ipod`, run `bash scripts/install-ncspot.sh config`
and `systemctl --user restart ncspot` so it follows the new speaker.
