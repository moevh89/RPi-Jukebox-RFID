import React, { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  FormControlLabel,
  FormGroup,
  Switch,
  Typography,
} from '@mui/material';

import request from '../../../../utils/request';

const SETTINGS = ['resume', 'shuffle', 'loop', 'single'];

// Playback settings of a folder: resume, shuffle, repeat. Saved at once when a switch is changed
const FolderSettingsDialog = ({ folder, open, onClose }) => {
  const { t } = useTranslation();

  const [config, setConfig] = useState(undefined);
  const [error, setError] = useState(undefined);

  const load = useCallback(async () => {
    setConfig(undefined);
    const { result, error } = await request('getFolderConfig', { folder });
    if (error) {
      setError(String(error));
      return;
    }
    setError(undefined);
    setConfig(result);
  }, [folder]);

  useEffect(() => {
    if (open) {
      load();
    }
  }, [open, load]);

  const change = async (name, value) => {
    const { result, error } = await request('setFolderConfig', { folder, [name]: value });
    if (error) {
      setError(String(error));
      return;
    }
    setError(undefined);
    setConfig(result);
  };

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="xs">
      <DialogTitle>{t('library.folders.settings.title')}</DialogTitle>
      <DialogContent>
        <DialogContentText sx={{ wordBreak: 'break-word' }}>
          {t('library.folders.settings.folder', { folder })}
        </DialogContentText>
        {error && <Alert severity="error" sx={{ marginTop: '10px' }}>{error}</Alert>}
        {!config && !error && <Typography sx={{ marginTop: '10px' }}>{t('general.loading')}</Typography>}
        {config &&
          <FormGroup sx={{ marginTop: '10px' }}>
            {SETTINGS.map((name) =>
              <FormControlLabel
                key={name}
                label={t(`library.folders.settings.${name}`)}
                control={
                  <Switch
                    checked={Boolean(config[name])}
                    onChange={(event) => change(name, event.target.checked)}
                  />
                }
              />
            )}
          </FormGroup>
        }
        {config &&
          <DialogContentText variant="body2" sx={{ marginTop: '10px' }}>
            {t('library.folders.settings.hint')}
          </DialogContentText>
        }
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{t('library.folders.settings.close')}</Button>
      </DialogActions>
    </Dialog>
  );
};

export default FolderSettingsDialog;
