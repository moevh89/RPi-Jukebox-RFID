# Music from a YouTube link

In the **Library** the YouTube icon (next to the upload icon) opens a window: paste the link of a YouTube video, choose
or type a folder and press **Convert**. The Jukebox downloads the video into a temporary folder, converts the audio to
MP3 and adds the file to the folder. The temporary files are deleted. You can close the window while it works.

> [!NOTE]
> Use this only for content you are allowed to copy, for example your own videos or content with a free license.
> The terms of use of YouTube and the copyright of the content apply.

Only links to YouTube are accepted, and only one video per link (a link to a playlist converts its first video). One
conversion runs at a time. Videos longer than 3 hours and live streams are refused. The conversion is slow on a
Raspberry Pi 3: about as long as the video lasts, or a little less.

## Installation

The converter needs `ffmpeg` and the program `yt-dlp`:

```bash
sudo apt install ffmpeg
cd ~/RPi-Jukebox-RFID
./run_update_yt_dlp.sh
```

The script installs the official standalone `yt-dlp` (it brings its own Python) into `shared/tools/yt-dlp`. No restart
of the Jukebox is needed. Add `audioimport: audioimport` to the `modules` section of `shared/settings/jukebox.yaml` if
it is missing (see [Upload](./audio-upload.md)).

YouTube changes often and breaks old versions of yt-dlp. When conversions start to fail, run `./run_update_yt_dlp.sh`
again.

## Configuration

```yaml
audioimport:
  youtube:
    enable: true
    ytdlp_path: ''           # empty: look in the PATH and in shared/tools/yt-dlp
    audio_format: mp3        # mp3, m4a, opus, flac, wav ...
    audio_quality: '0'       # 0 (best) ... 10 (worst)
    js_runtime: ''           # e.g. node, needs Node.js 22 or newer. Empty: not used
    max_duration_minutes: 180
    max_job_minutes: 30
```

Recent yt-dlp versions want a JavaScript runtime (Deno, or Node.js 22 or newer) for YouTube. Without one, the audio of
most videos still works, only some formats are missing. If conversions fail with a hint about a JavaScript runtime,
install Node.js 22 or newer and set `js_runtime: node`.
