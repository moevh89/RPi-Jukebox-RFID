#!/usr/bin/env bash

# Spotify support: librespot as Spotify Connect device
#
# The librespot binary is taken from the Raspotify package (prebuilt for ARMv7, ARM64 and x86_64, building librespot
# on the Raspberry Pi would take hours). Raspotify's own system service is switched off. Instead librespot runs as
# user service of the Jukebox, so it can use the same PulseAudio as MPD.
# The Python side (spotipy) is part of requirements.txt, the Jukebox plugin is configured in jukebox.yaml.

JUKEBOX_LIBRESPOT_SERVICE_NAME="${SYSTEMD_USR_PATH}/librespot.service"
RASPOTIFY_KEY_FILE="/usr/share/keyrings/raspotify_key.asc"
RASPOTIFY_APT_LIST="/etc/apt/sources.list.d/raspotify.list"

_spotify_install_librespot() {
  print_lc "  Install librespot (from the Raspotify package)"

  if [ -x /usr/bin/librespot ]; then
    print_lc "    Skipping. librespot already installed"
    return
  fi

  sudo curl -sSfL https://dtcooper.github.io/raspotify/key.asc -o "${RASPOTIFY_KEY_FILE}" || exit_on_error "ERROR: Cannot download the Raspotify key"
  sudo chmod 644 "${RASPOTIFY_KEY_FILE}"
  echo "deb [signed-by=${RASPOTIFY_KEY_FILE}] https://dtcooper.github.io/raspotify raspotify main" | sudo tee "${RASPOTIFY_APT_LIST}"

  sudo apt-get -y update && sudo apt-get -y install raspotify \
    --no-install-recommends \
    --allow-downgrades \
    --allow-remove-essential \
    --allow-change-held-packages
}

_spotify_disable_raspotify_service() {
  print_lc "  Switch off the Raspotify system service (librespot runs as Jukebox user service)"
  # The package enables and starts its own service on installation. It would use the same device name and ALSA directly
  sudo systemctl disable --now raspotify.service || log "    INFO: raspotify.service was not enabled"
}

_spotify_register_as_service() {
  print_lc "  Register librespot user service"

  mkdir -p "${HOME_PATH}/.config/librespot"

  sudo cp -f "${INSTALLATION_PATH}/resources/default-services/librespot.service" "${JUKEBOX_LIBRESPOT_SERVICE_NAME}"
  sudo sed -i "s|%%DEVICE_NAME%%|${SPOTIFY_DEVICE_NAME}|g" "${JUKEBOX_LIBRESPOT_SERVICE_NAME}"
  sudo chmod 644 "${JUKEBOX_LIBRESPOT_SERVICE_NAME}"

  systemctl --user daemon-reload
  systemctl --user enable librespot.service
}

_spotify_tell_next_steps() {
  local tmp_fin_message="Spotify: librespot is installed, but Spotify is not active in the Jukebox yet.
  1. Create a Spotify app and note its Client ID (see documentation/builders/spotify.md).
  2. In ${SETTINGS_PATH}/jukebox.yaml set playerspotify: enable: true and client_id: '<your Client ID>'.
  3. After the next boot, find the pairing code with 'journalctl --user -u librespot' and enter it at https://spotify.com/pair.
  4. Run ${INSTALLATION_PATH}/run_spotify_login.sh once and restart the Jukebox."
  FIN_MESSAGE="${FIN_MESSAGE:+$FIN_MESSAGE\n}${tmp_fin_message}"
}

_spotify_check() {
    print_verify_installation

    verify_files_exists /usr/bin/librespot
    verify_files_chmod_chown 644 root root "${JUKEBOX_LIBRESPOT_SERVICE_NAME}"
    verify_file_contains_string "${SPOTIFY_DEVICE_NAME}" "${JUKEBOX_LIBRESPOT_SERVICE_NAME}"
    verify_service_enablement librespot.service enabled --user
    verify_optional_service_enablement raspotify.service disabled
}

_run_setup_spotify() {
    _spotify_install_librespot
    _spotify_disable_raspotify_service
    _spotify_register_as_service
    _spotify_check
    _spotify_tell_next_steps
}

setup_spotify() {
    if [ "$ENABLE_SPOTIFY" == true ] ; then
        run_with_log_frame _run_setup_spotify "Install Spotify support (librespot)"
    fi
}
