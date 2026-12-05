# Spotify

RFID cards can start your Spotify playlists, albums, podcasts and tracks on the Jukebox.

The Jukebox does this with two parts:

- **librespot** is a Spotify Connect device on the Jukebox. It plays the audio through the same PulseAudio as MPD.
- The **Jukebox Spotify plugin** (`playerspotify`) tells Spotify via the Spotify Web API what librespot shall play,
  and relays the player controls (play, pause, next, ...) and the playback status.

> [!IMPORTANT]
> A **Spotify Premium** account is required (for Spotify Connect and for the Web API).
> Spotify support is not available on Raspberry Pi 1 and Zero 1 ('ARMv6' models).

## Set up

### 1. Install librespot

Answer the question about Spotify support in the installer with yes. This installs librespot from the
[Raspotify](https://github.com/dtcooper/raspotify) package and starts it as user service `librespot`
(Raspotify's own system service is switched off).

For an existing installation, install librespot (for example via the Raspotify package) and set up the `librespot`
user service by hand along the lines of `resources/default-services/librespot.service`.
Also make sure the Python package `spotipy` is installed (`pip install -r requirements.txt`).

### 2. Create a Spotify app

1. Open the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) and create an app.
2. As **Redirect URI** enter `http://127.0.0.1:8888/callback` (it must be the IP address, `localhost` is not accepted).
3. For **Which API/SDKs are you planning to use?** select **Web API** only.
4. Open the app's settings and copy the **Client ID**. The Client Secret is not needed.

### 3. Configure the Jukebox

In `shared/settings/jukebox.yaml` set:

```yaml
playerspotify:
  enable: true
  client_id: '<your Client ID>'
  device_name: Phoniebox
```

`device_name` must be the same name librespot is started with (`--name` in the `librespot` service).

### 4. Log librespot in to your Spotify account

Without a stored login librespot shows a pairing code in its log:

```bash
journalctl --user -u librespot
```

Enter the code at [spotify.com/pair](https://www.spotify.com/pair) on your phone or computer. librespot stores the login in
`~/.config/librespot`, so this is needed only once.

### 5. Log the Jukebox in to your Spotify account

Run the login tool on the Jukebox:

```bash
~/RPi-Jukebox-RFID/run_spotify_login.sh
```

It prints a link. Open it on your phone or computer, log in and allow access. Spotify then redirects to an address that
cannot be opened, the browser shows an error page. That is expected: copy the **complete address from the browser's
address bar** and paste it into the tool. The tool saves the token in `shared/settings/spotify_token.json`
and shows your first playlists and whether the Spotify device `Phoniebox` was found.

The Jukebox asks for permission to read and control the playback and to read your playlists (also private and
collaborative ones). The permission for the playlists is meant for listing them in the Web App, which is not
implemented yet. If these permissions are ever changed in the code, the tool must be run again.

Restart the Jukebox to apply the settings: `systemctl --user restart jukebox-daemon.service`.

## Use Spotify with cards

Register a card with the alias `play_spotify` and the Spotify link or URI as argument.
In the Spotify app use _Share_ and _Copy link_ for the link of a playlist, album, track or podcast.

```yaml
'04A1B2C3':
      alias: play_spotify
      args: https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M
```

The argument can be a link (`https://open.spotify.com/...`) or a URI (`spotify:playlist:...`) of a playlist, album,
artist, podcast, track or episode. Your own private playlists work as well.

While Spotify plays, the player controls (play, pause, next, volume, ...) of the Web App, buttons and cards control Spotify.
When something from the local music library is started, Spotify is stopped.

## Troubleshooting

- **The log says "Spotify device ... not found"**: librespot is not running or not logged in, or its name differs from
  `playerspotify.device_name`. Check `systemctl --user status librespot` and `journalctl --user -u librespot`.
- **The log says "No valid Spotify login token"**: run `run_spotify_login.sh` again.
- **Control returns to the local player after a while**: When Spotify no longer plays on the Jukebox (for example after
  switching to another device, or if Spotify closes a long-paused session) control goes back to the local player.
  Start the card again.
- Spotify has its own volume setting for the librespot device, which is separate from the Jukebox volume.
