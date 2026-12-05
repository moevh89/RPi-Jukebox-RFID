// A Spotify URI (spotify:playlist:<id>) or a link (https://open.spotify.com/playlist/<id>)
// of a playlist, album, artist, podcast, track or episode
const SPOTIFY_LINK = new RegExp(
  '^(spotify:(track|album|playlist|artist|show|episode):[A-Za-z0-9]+'
  + '|https?://open\\.spotify\\.com/(intl-[a-z]+/)?(track|album|playlist|artist|show|episode)/[A-Za-z0-9]+.*)$'
);

const isSpotifyLink = (text) => SPOTIFY_LINK.test((text || '').trim());

export { isSpotifyLink };
