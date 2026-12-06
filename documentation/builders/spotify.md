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

### 3. Log librespot in to your Spotify account

Without a stored login librespot shows a pairing code in its log:

```bash
journalctl --user -u librespot
```

Enter the code at [spotify.com/pair](https://www.spotify.com/pair) on your phone or computer. librespot stores the login in
`~/.config/librespot`, so this is needed only once.

### 4. Set up Spotify in the Web App

Open the Web App, go to **Settings** and find the card **Spotify**:

1. Switch **Enable Spotify** on.
2. Enter the **Client ID** of your Spotify app and save.
3. Click **Log in to Spotify** and then **Open Spotify login**. Log in and allow access.
4. Spotify then redirects to an address that cannot be opened, the browser shows an error page. That is expected:
   copy the **complete address from the browser's address bar**, paste it into the field in the Web App and click
   **Complete login**.

The card then shows **Ready** and whether Spotify knows the playback device. Changes apply immediately, there is no
need to restart the Jukebox. Saving a different Client ID removes the current login. **Log out** removes it as well.

The name of the playback device (`Phoniebox`) is shown for information only. It is set in the `librespot` service
(`--name`) and in `playerspotify.device_name` in `shared/settings/jukebox.yaml`. Both must be the same.

> [!NOTE]
> The card needs the line `spotify: playerspotify` under `modules: named:` in `shared/settings/jukebox.yaml`
> (right after `player: playermpd`). New installations have it, for an older installation add it once and restart the
> Jukebox.

#### Without the Web App

The same can be done on the command line. In `shared/settings/jukebox.yaml` set:

```yaml
playerspotify:
  enable: true
  client_id: '<your Client ID>'
```

Then run the login tool on the Jukebox. It prints a link, you paste the address from the browser as above:

```bash
~/RPi-Jukebox-RFID/run_spotify_login.sh
```

The tool saves the token in `shared/settings/spotify_token.json` and shows your first playlists and whether the Spotify
device `Phoniebox` was found. Restart the Jukebox afterwards: `systemctl --user restart jukebox-daemon.service`.

The Jukebox asks for permission to read and control the playback and to read your playlists (also private and
collaborative ones). The permission for the playlists is meant for listing them in the Web App, which is not
implemented yet. If these permissions are ever changed in the code, the login must be done again.

## Use Spotify with cards

### In the Web App

Open **Cards**, swipe the card on the reader (or enter its ID) and choose the action **Spotify**:

- **Select playlist** shows the playlists of your Spotify account (your own, followed and collaborative ones). Tap one to
  assign it to the card.
- For albums, podcasts, tracks or somebody else's playlist paste the link into **Spotify link or URI** and use it.
  In the Spotify app use _Share_ and _Copy link_ to get it.

Save the card. Spotify must be set up and logged in (see above), otherwise the list of playlists shows an error.

### In the configuration file

Register a card with the alias `play_spotify` and the Spotify link or URI as argument.

```yaml
'04A1B2C3':
      alias: play_spotify
      args: https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M
```

The argument can be a link (`https://open.spotify.com/...`) or a URI (`spotify:playlist:...`) of a playlist, album,
artist, podcast, track or episode. Your own private playlists work as well.

While Spotify plays, the player controls (play, pause, next, volume, ...) of the Web App, buttons and cards control Spotify.
When something from the local music library is started, Spotify is stopped.

### Swiping the same card again (second swipe)

What happens when a card is swiped again while its content is still the current one is set in the Web App under
**Settings**, **Second swipe**, and applies to music from the library and to Spotify alike: start again from the
beginning, toggle pause/play, skip to the next track, do nothing, or start again only if playback has stopped.
If playback has stopped, the card is simply started again, except with _do nothing_.

## Play from the Spotify app

Open the Spotify app (same account), tap _Devices_ and choose the Jukebox (the device name, `Phoniebox` by default).
Spotify then plays on the Jukebox without a card. Within a few seconds the Jukebox notices it and takes over:
local music (MPD) is paused, and the Web App, buttons and timers control Spotify, the Web App shows title and cover.

Only music that is playing is taken over. Starting a card, folder or album from the local library stops Spotify again.

The Jukebox looks for Spotify playing on its device every `playerspotify.idle_poll_interval` seconds (default 5,
`0` switches this off). Every look is a request to Spotify, which limits the number of requests. If Spotify reports
that limit, the Jukebox pauses all requests for the time Spotify asks for (see the log).

After the Jukebox stopped Spotify itself (for example because a local card started), it does not take Spotify over
again for `playerspotify.takeover_cooldown` seconds (default 15). Spotify may still report "playing" for a moment,
which would look like a start from outside and stop the local music again.

## Troubleshooting

- **The log says "Spotify device ... not found"**: librespot is not running or not logged in, or its name differs from
  `playerspotify.device_name`. Check `systemctl --user status librespot` and `journalctl --user -u librespot`.
- **The card shows "Login required"**: log in again (or run `run_spotify_login.sh`).
- **Control returns to the local player after a while**: When Spotify no longer plays on the Jukebox (for example after
  switching to another device, or if Spotify closes a long-paused session) control goes back to the local player.
  Start the card again.
- Spotify has its own volume setting for the librespot device, which is separate from the Jukebox volume.
