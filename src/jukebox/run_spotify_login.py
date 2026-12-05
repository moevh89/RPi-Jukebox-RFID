#!/usr/bin/env python
"""
One-time Spotify login for the Jukebox

Run this once after enabling Spotify in the Jukebox settings (``playerspotify.enable`` and ``playerspotify.client_id``)
to create the token file the Jukebox uses to control Spotify. Can be re-run at any time, e.g. to change the account.

The tool works on a Jukebox without screen and browser:

1. It prints a link. Open it on your phone or computer and log in with your Spotify account.
2. Spotify then redirects to an address that cannot be opened (the page shows an error). That is expected.
   Copy the complete address from the browser's address bar and paste it here.

For more information see [Spotify](../../documentation/builders/spotify.md).
"""
import argparse
import os
import sys

from ruamel.yaml import YAML

from components.playerspotify import login


def read_settings(conffile: str) -> dict:
    """Read the playerspotify section from the Jukebox config file. Missing file or section gives empty settings"""
    if not os.path.exists(conffile):
        return {}
    with open(conffile, 'r') as f:
        return (YAML(typ='safe').load(f) or {}).get('playerspotify') or {}


def main(argv=None) -> int:
    script_path = os.path.abspath(os.path.dirname(os.path.realpath(__file__)))
    conffile_default = os.path.abspath(os.path.join(script_path, '../../shared/settings/jukebox.yaml'))

    parser = argparse.ArgumentParser(description="One-time Spotify login for the Jukebox")
    parser.add_argument("-c", "--conffile", metavar="FILE", default=conffile_default,
                        help=f"Jukebox configuration file [default: '{conffile_default}']")
    parser.add_argument("--client-id", metavar="ID", help="Client ID of your Spotify app [default: from config file]")
    args = parser.parse_args(argv)

    settings = read_settings(args.conffile)
    client_id = args.client_id or settings.get('client_id')
    redirect_uri = settings.get('redirect_uri', 'http://127.0.0.1:8888/callback')
    token_cache = settings.get('token_cache', '../../shared/settings/spotify_token.json')
    if not os.path.isabs(os.path.expanduser(token_cache)):
        token_cache = os.path.join(script_path, token_cache)
    device_name = settings.get('device_name', 'Phoniebox')

    if not client_id:
        print(f"No Client ID. Set playerspotify.client_id in '{args.conffile}' or use --client-id.")
        return 1

    auth_manager = login.create_auth_manager(client_id, redirect_uri, token_cache)
    print("\n1. Open this link, log in to Spotify and allow access:\n")
    print(login.start_login(auth_manager))
    print(f"\n2. The browser will then show an error page for '{redirect_uri}'. That is expected.\n"
          "   Copy the complete address from the browser's address bar and paste it here.\n")
    redirected_url = input("Address: ").strip()

    failed, reason = login.parse_error(redirected_url)
    if failed:
        print(f"Spotify reported: {reason}")
        return 1
    try:
        login.finish_login(auth_manager, redirected_url)
    except Exception as e:
        print(f"Login failed: {e}")
        return 1
    print(f"\nLogin successful. Token saved to '{token_cache}'.")

    # Check that the login works as intended
    try:
        import spotipy
        sp = spotipy.Spotify(auth_manager=auth_manager, requests_timeout=10)
        playlists = sp.current_user_playlists(limit=5).get('items', [])
        print(f"Playlist access OK. Your first playlists: {[p['name'] for p in playlists]}")
        names = [d.get('name') for d in sp.devices().get('devices', [])]
        if device_name in names:
            print(f"Spotify device '{device_name}' found.")
        else:
            print(f"Spotify device '{device_name}' is not visible yet (visible: {names}).\n"
                  "Is librespot running and logged in? See the Spotify guide.")
    except Exception as e:
        print(f"Login saved, but the check failed: {e.__class__.__name__}: {e}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
