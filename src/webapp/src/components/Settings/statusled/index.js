import React, { useEffect } from 'react';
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

import useRequestState from '../../../utils/useRequestState';

const SettingsStatusLed = () => {
  const { t } = useTranslation();

  // { available: bool, muted: bool, pulsing: bool }
  const { status, error, setError, run } = useRequestState();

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
