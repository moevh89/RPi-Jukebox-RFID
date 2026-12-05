"""
Spotify login: PKCE authorization against the Spotify Web API

Shared by the plugin (checks for a valid cached token) and the one-time login tool ``run_spotify_login.py``.
Only the Client ID is needed (no Client Secret), so there is no secret to keep on the Jukebox besides the token file.
"""
import os
from typing import Tuple

# Permissions requested from the user:
# - playback state / control: read the player status, start playback and send transport commands
# - playlist-read-private / -collaborative: list the user's own playlists (private and collaborative ones)
# Changing this requires a new login, because the token cache is checked against these.
SPOTIFY_SCOPE = ('user-read-playback-state user-modify-playback-state '
                 'playlist-read-private playlist-read-collaborative')


def create_auth_manager(client_id: str, redirect_uri: str, token_cache: str):
    """
    Create the PKCE auth manager with a token file as cache

    ``open_browser`` is off: nobody can answer a browser prompt on a headless Jukebox.
    """
    from spotipy.cache_handler import CacheFileHandler
    from spotipy.oauth2 import SpotifyPKCE

    cache_handler = CacheFileHandler(cache_path=os.path.expanduser(token_cache))
    return SpotifyPKCE(client_id=client_id, redirect_uri=redirect_uri, scope=SPOTIFY_SCOPE,
                       cache_handler=cache_handler, open_browser=False)


def has_valid_token(auth_manager) -> bool:
    """True, if the cache holds a token covering all requested permissions. An expired token is refreshed."""
    return auth_manager.validate_token(auth_manager.cache_handler.get_cached_token()) is not None


def start_login(auth_manager) -> str:
    """Return the URL the user has to open to log in and grant the permissions"""
    return auth_manager.get_authorize_url()


def finish_login(auth_manager, redirected_url: str) -> None:
    """
    Complete the login with the URL the browser was redirected to, and write the token file

    After the login Spotify redirects to the redirect URI, where nothing is listening on the Jukebox: the browser shows
    an error page. That is expected, the address in the browser's address bar contains the code we need.

    :raises ValueError: if the pasted text does not contain an authorization code
    """
    code = auth_manager.parse_response_code(redirected_url.strip())
    if not code or code.startswith(('http://', 'https://')):
        raise ValueError("No authorization code found. Paste the complete address from the browser's address bar, "
                         "starting with the redirect URI and containing 'code='")
    auth_manager.get_access_token(code=code, check_cache=False)
    # The token file contains the refresh token: keep it private
    os.chmod(os.path.expanduser(auth_manager.cache_handler.cache_path), 0o600)


def parse_error(redirected_url: str) -> Tuple[bool, str]:
    """If the redirect URL reports an error (e.g. access denied), return (True, error text)"""
    from urllib.parse import parse_qs, urlparse
    query = parse_qs(urlparse(redirected_url.strip()).query)
    if 'error' in query:
        return True, query['error'][0]
    return False, ''
