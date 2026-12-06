import React, { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  Alert,
  Card,
  CardContent,
  CardHeader,
  Divider,
  FormControlLabel,
  Grid,
  Switch,
} from '@mui/material';

import request from '../../../utils/request';

const SettingsStatusLed = () => {
  const { t } = useTranslation();

  // { available: bool, muted: bool, pulsing: bool }
  const [status, setStatus] = useState(undefined);
  const [error, setError] = useState(undefined);

  const run = useCallback(async (command, kwargs) => {
    const { result, error } = await request(command, kwargs);
    if (error) {
      setError(String(error));
      return;
    }
    setError(undefined);
    setStatus(result);
  }, []);

  useEffect(() => {
    run('statusLedStatus');
  }, [run]);

  // Nothing to show on a box without status LED (and while the first answer is missing)
  if (!error && !status?.available) {
    return null;
  }

  return (
    <Card>
      <CardHeader
        title={t('settings.statusled.title')}
        subheader={t('settings.statusled.description')}
      />
      <Divider />
      <CardContent>
        <Grid container direction="column" spacing={1}>
          {error && (
            <Grid item>
              <Alert severity="error" onClose={() => setError(undefined)}>
                {t('settings.statusled.unavailable', { error })}
              </Alert>
            </Grid>
          )}
          {status?.available && (
            <Grid item>
              <FormControlLabel
                label={t('settings.statusled.off')}
                control={
                  <Switch
                    checked={Boolean(status.muted)}
                    onChange={(event) => run('statusLedSetOff', { off: event.target.checked })}
                  />
                }
              />
            </Grid>
          )}
        </Grid>
      </CardContent>
    </Card>
  );
};

export default SettingsStatusLed;
