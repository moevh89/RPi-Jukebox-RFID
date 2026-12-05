import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  Button,
  Grid,
  TextField,
  Typography,
} from '@mui/material';

import KeyboardArrowRightIcon from '@mui/icons-material/KeyboardArrowRight';

import { getActionAndCommand, getArgsValues } from '../../../utils';
import PlaylistDialog from './playlist-dialog';
import { isSpotifyLink } from './utils';

const SelectSpotify = ({
  actionData,
  handleActionDataChange,
}) => {
  const { t } = useTranslation();
  const { action } = getActionAndCommand(actionData);
  const [uri] = getArgsValues(actionData);

  const [dialogOpen, setDialogOpen] = useState(false);
  const [link, setLink] = useState('');

  const selectUri = (selectedUri) => {
    handleActionDataChange(action, 'play_spotify', { uri: selectedUri });
  };

  const handleSelectPlaylist = ({ uri: playlistUri }) => {
    setDialogOpen(false);
    selectUri(playlistUri);
  };

  const handleUseLink = () => {
    selectUri(link.trim());
    setLink('');
  };

  const linkInvalid = link.trim() !== '' && !isSpotifyLink(link);

  return (
    <Grid container spacing={2}>
      <Grid item xs={12}>
        <Typography>
          {uri
            ? t('cards.controls.actions.spotify.selected', { uri })
            : t('cards.controls.actions.spotify.nothing-selected')}
        </Typography>
      </Grid>

      <Grid item xs={12} sx={{ display: 'flex', justifyContent: 'center' }}>
        <Button
          variant="outlined"
          onClick={() => setDialogOpen(true)}
          endIcon={<KeyboardArrowRightIcon />}
        >
          {t('cards.controls.actions.spotify.select-playlist')}
        </Button>
      </Grid>

      <Grid item xs={12}>
        <TextField
          fullWidth
          size="small"
          label={t('cards.controls.actions.spotify.link')}
          value={link}
          onChange={(event) => setLink(event.target.value)}
          error={linkInvalid}
          helperText={linkInvalid
            ? t('cards.controls.actions.spotify.link-invalid')
            : t('cards.controls.actions.spotify.link-help')}
          inputProps={{ autoCapitalize: 'none', autoCorrect: 'off', spellCheck: false }}
        />
        <Button
          sx={{ marginTop: 1 }}
          variant="outlined"
          disabled={!link.trim() || linkInvalid}
          onClick={handleUseLink}
        >
          {t('cards.controls.actions.spotify.use-link')}
        </Button>
      </Grid>

      <PlaylistDialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        onSelect={handleSelectPlaylist}
      />
    </Grid>
  );
};

export default SelectSpotify;
