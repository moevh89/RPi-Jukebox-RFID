# Upload music from the Web App

In the **Library** the upload icon (arrow into a page, next to the search icon) opens a window to upload audio files
into the music library. Choose or type a folder name (new folders are created), choose one or more files and press
**Upload**. Afterwards MPD updates its database, and the music shows up in the library within moments.

Accepted file types: MP3, M4A, AAC, OGG, OPUS, FLAC, WAV, WMA. A file must be readable as audio, otherwise it is
refused. An existing file is never overwritten, a number is added to the name of the new one instead.

The files are sent in small pieces over the same connection the Web App always uses, so no extra setup is needed.
The upload only works while the Web App stays open.

## Configuration

```yaml
audioimport:
  upload:
    enable: true
    max_file_mb: 500
```

Add `audioimport: audioimport` to the `modules` section of `shared/settings/jukebox.yaml` if it is missing (old
configuration files do not have it). Unfinished uploads are kept in `shared/upload_tmp` and removed after an hour.

> [!NOTE]
> Like everything else in the Web App, the upload needs no password. Everybody in your network can upload files.
> The target is restricted to folders inside the music library and to audio file types.
