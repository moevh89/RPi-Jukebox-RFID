# Hardware test checklist: Spotify, second swipe, timers, folder settings

Branch: `ccr-c0127192-k3tnvf-v3` of the fork `moevh89/RPi-Jukebox-RFID`.
Everything below was covered by automated tests with mocks only. Nothing has run on a real Raspberry Pi yet.
Note down what does not work, with the output of `journalctl --user -u jukebox-daemon -n 100` (or the log you use).

## 0. Install

New installation from the fork branch (Raspberry Pi OS, see the installation documentation):

```bash
cd; GIT_USER='moevh89' GIT_BRANCH='ccr-c0127192-k3tnvf-v3' bash <(wget -qO- https://raw.githubusercontent.com/moevh89/RPi-Jukebox-RFID/ccr-c0127192-k3tnvf-v3/installation/install-jukebox.sh)
```

- Answer **yes** to Spotify support.
- For a fork the installer asks **Do you want to build the Web App?** Answer yes. The pre-built Web App of the official
  repository does not contain the new settings pages. If the build fails, run
  `cd ~/RPi-Jukebox-RFID/src/webapp && ./run_rebuild.sh -u`.

Existing installation: update the files, then add the line `spotify: playerspotify` below `player: playermpd` in the
`modules: named:` section of `shared/settings/jukebox.yaml`, install `spotipy` in the Jukebox's Python environment,
set up librespot (see `documentation/builders/spotify.md`) and rebuild the Web App.

## 1. Spotify setup (see `documentation/builders/spotify.md`)

- [ ] `systemctl --user status librespot` is active
- [ ] Pairing code from `journalctl --user -u librespot` accepted at spotify.com/pair
- [ ] Web App, Settings, Spotify: enable, enter Client ID, log in, paste the redirected address
- [ ] The card shows **Ready**, and **device found** is yes. If not: write down what it shows
- [ ] Settings page: Spotify card and all other cards render correctly on the phone

## 2. Spotify with cards

- [ ] Cards, new card, action **Spotify**, **Select playlist** lists your playlists
- [ ] Assign a playlist to a card. Swipe it: playlist plays on the box
- [ ] Web App player shows title, artist and **cover**
- [ ] Pause, next, previous, seek, volume in the Web App act on Spotify
- [ ] A card with an album link or a track link plays
- [ ] A card for a local folder: Spotify stops, local music plays

## 3. Play from the Spotify app

- [ ] Spotify app, Devices, choose the Jukebox, play something
- [ ] Within about 5 s the Web App shows the track. Local music (if playing) is paused
- [ ] Pause and next in the Web App act on Spotify
- [ ] Spotify paused in the app: the Jukebox does not grab control

## 4. Second swipe (Settings, Second swipe)

For both a local folder card and a Spotify card, try each option and swipe the same card twice:

- [ ] Start again: starts from the beginning
- [ ] Pause/play: toggles
- [ ] Next track: skips
- [ ] Do nothing: nothing happens, also when playback has stopped
- [ ] Only start if stopped: nothing while playing or paused, starts again after stop
- [ ] The choice survives a restart of the Jukebox

## 5. Timers (Settings, Timers)

- [ ] Set the shutdown timer to a time, cancel it, open **Set** again: the time is preselected
- [ ] Same after a restart of the Jukebox
- [ ] Same for the stop-player timer and the volume fade-out timer
- [ ] A short timer (e.g. 2 min stop-player) really stops the player

## 6. Folder settings (Library, folders, tune icon next to a folder)

- [ ] The dialog opens and shows four switches. Opening does not start the folder
- [ ] **Shuffle** on, start the folder (from the list and by card): random order. Off: in order
- [ ] **Repeat playlist** on: after the last song it starts again. **Repeat song**: the same song repeats
- [ ] **Resume** on: play into the 3rd song, pause or stop, start the folder again (also by card): continues there
- [ ] Resume, then pull the power (no shutdown) after 1 minute of playing: after boot, starting the folder continues
  within about 30 s of where it was
- [ ] Resume, let the folder play to its end, start it again: begins with the first song
- [ ] A folder with all switches off: starting it switches shuffle and repeat off, also if turned on before in the player

## 7. Bluetooth speaker (Settings, Bluetooth)

- [ ] `systemctl is-active bluetooth` is `active` and `pip show jeepney` works in the Jukebox's virtual environment
- [ ] **Start pairing mode** shows the countdown. The box is visible on the phone and pairs without a PIN
- [ ] A sound plays when the pairing mode starts, and another one when the phone connects
- [ ] After the countdown (or **Stop pairing mode**) the box is no longer visible and a second phone cannot pair
- [ ] Music from the phone plays on the box. The player shows title and artist
- [ ] GPIO buttons play, pause, next and previous act on the phone. The volume buttons change the loudness
- [ ] Play a folder by card while the phone plays: the phone pauses, MPD plays, the phone does not take over again
- [ ] Press play on the phone while MPD plays: MPD pauses, the buttons control the phone
- [ ] Switch off Bluetooth on the phone: after a few seconds the buttons control MPD again
- [ ] After a reboot of the box the paired phone connects by itself

## 8. Upload (Library, upload icon)

- [ ] The window lists the existing folders. A new folder name can be typed
- [ ] Upload of an MP3 (a few MB) into a new folder: progress bar, "Uploaded", the folder shows up in the library
- [ ] Several files at once, also one of about 100 MB: no timeout, the Web App stays usable
- [ ] The same file again: stored as `name (1).mp3`, the first one is untouched
- [ ] A text file renamed to `.mp3` is refused ("not a readable audio file"), nothing is left in the folder
- [ ] **Cancel** during an upload: the rest is skipped, `shared/upload_tmp` is empty afterwards
- [ ] The folder can be played by card, resume and shuffle work like for folders copied by Samba

## 9. YouTube converter (Library, YouTube icon)

- [ ] Without `yt-dlp` the window shows the hint to run `./run_update_yt_dlp.sh`. After the script, it works without restart
- [ ] A short video you may use: progress while downloading, then "converting", then the file is in the folder
- [ ] The result plays, title and artist are filled (metadata), the temporary folder `shared/upload_tmp` is empty
- [ ] Closing the window during the conversion: it continues, opening the window again shows it
- [ ] **Stop** during the conversion: nothing is added, no `yt-dlp` or `ffmpeg` process stays (`pgrep -a ffmpeg`)
- [ ] A link that is not YouTube, and a playlist link, are handled with a clear message / only the first video
- [ ] Conversion running while a folder plays: the music does not stutter too much (Raspberry Pi 3)

## 10. Status LED and pairing button

- [ ] Settings, Status LED, switch on: the LED goes off. Switch off: it is on again.
- [ ] Start the pairing mode in the Web App: the LED pulses, and stops pulsing after Stop or when the time is up.
- [ ] With the LED switched off, the pairing mode still pulses it, afterwards it is off again.
- [ ] Hold both skip buttons for 5 seconds: pairing mode starts (sound, pulsing LED).
- [ ] Press both skip buttons briefly: play/pause (when you release them).
- [ ] Connect the phone while the log runs (`journalctl --user -u jukebox-daemon -f`): the output stays on the speakers,
  no wrong switch (see `toggle_on_connect` in the Bluetooth speaker docs).
- [ ] Spotify: start a card of the local library while Spotify plays on the Jukebox: Spotify stays paused (cooldown).
- [ ] Idle shutdown: with `timers.idle_shutdown.timeout_sec` above 0, restart the daemon: the value is unchanged.
- [ ] Power button (hold 2 s) shuts down, volume buttons change the volume, both volume buttons: 30 min shutdown timer.

## Not covered

Raspberry Pi 1 / Zero 1 (ARMv6): Spotify is not supported there.
