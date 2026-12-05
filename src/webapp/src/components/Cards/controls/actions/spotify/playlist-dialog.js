import React, { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  Alert,
  Avatar,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  List,
  ListItemAvatar,
  ListItemButton,
  ListItemText,
  Typography,
} from '@mui/material';

import QueueMusicIcon from '@mui/icons-material/QueueMusic';

import request from '../../../../../utils/request';

const PlaylistDialog = ({ open, onClose, onSelect }) => {
  const { t } = useTranslation();
  const [playlists, setPlaylists] = useState(undefined);
  const [error, setError] = useState(undefined);

  // Load the playlists each time the dialog opens, they may have changed in the Spotify app
  useEffect(() => {
    if (!open) {
      return;
    }
    let cancelled = false;
    const load = async () => {
      setPlaylists(undefined);
      setError(undefined);
      const { result, error } = await request('spotifyPlaylists');
      if (cancelled) {
        return;
      }
      if (error) {
        setError(String(error));
      } else {
        setPlaylists(result);
      }
    };
    load();
    return () => { cancelled = true; };
  }, [open]);

  const details = ({ owner, tracks }) => [
    owner,
    Number.isInteger(tracks) ? t('cards.controls.actions.spotify.tracks', { count: tracks }) : undefined,
  ].filter(Boolean).join(' · ');

  return (
    <Dialog open={open} onClose={onClose} fullWidth scroll="paper">
      <DialogTitle>{t('cards.controls.actions.spotify.select-playlist')}</DialogTitle>
      <DialogContent dividers>
        {error && <Alert severity="error">{error}</Alert>}
        {!error && playlists === undefined && <CircularProgress aria-label={t('cards.controls.actions.spotify.loading')} />}
        {playlists && playlists.length === 0 && (
          <Typography>{t('cards.controls.actions.spotify.no-playlists')}</Typography>
        )}
        {playlists && playlists.length > 0 && (
          <List>
            {playlists.map((playlist) => (
              <ListItemButton key={playlist.uri} onClick={() => onSelect(playlist)}>
                <ListItemAvatar>
                  <Avatar variant="rounded" src={playlist.image || undefined}>
                    <QueueMusicIcon />
                  </Avatar>
                </ListItemAvatar>
                <ListItemText primary={playlist.name} secondary={details(playlist)} />
              </ListItemButton>
            ))}
          </List>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{t('general.buttons.cancel')}</Button>
      </DialogActions>
    </Dialog>
  );
};

export default PlaylistDialog;
