import React, { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  Alert,
  Button,
  Card,
  CardContent,
  CardHeader,
  Divider,
  Grid,
  LinearProgress,
  Typography,
} from '@mui/material';

import request from '../../../utils/request';

// Seconds between status requests while the pairing mode is on
const POLL_INTERVAL_MS = 2000;
// The pairing mode lasts this long (the backend default), for the progress bar
const PAIRING_SECONDS = 180;

const SettingsBluetooth = () => {
  const { t } = useTranslation();

  // { active: bool, seconds_left: number }
  const [status, setStatus] = useState(undefined);
  const [error, setError] = useState(undefined);

  const run = useCallback(async (command) => {
    const { result, error } = await request(command);
    if (error) {
      setError(String(error));
      return;
    }
    setError(undefined);
    setStatus(result);
  }, []);

  useEffect(() => {
    run('bluetoothPairingStatus');
  }, [run]);

  // Follow the countdown while the pairing mode is on, so the card also shows when it ended by itself
  const active = Boolean(status?.active);
  useEffect(() => {
    if (!active) {
      return undefined;
    }
    const interval = setInterval(() => run('bluetoothPairingStatus'), POLL_INTERVAL_MS);
    return () => clearInterval(interval);
  }, [active, run]);

  const secondsLeft = status?.seconds_left ?? 0;

  return (
    <Card>
      <CardHeader
        title={t('settings.bluetooth.title')}
        subheader={t('settings.bluetooth.description')}
      />
      <Divider />
      <CardContent>
        <Grid container direction="column" spacing={1}>
          {error && (
            <Grid item>
              <Alert severity="error" onClose={() => setError(undefined)}>
                {t('settings.bluetooth.unavailable', { error })}
              </Alert>
            </Grid>
          )}
          {active && (
            <Grid item>
              <Typography>{t('settings.bluetooth.active', { seconds: secondsLeft })}</Typography>
              <LinearProgress
                variant="determinate"
                value={Math.min(100, (secondsLeft / PAIRING_SECONDS) * 100)}
                sx={{ marginTop: 1 }}
              />
            </Grid>
          )}
          <Grid item>
            {active ? (
              <Button variant="outlined" onClick={() => run('bluetoothStopPairing')}>
                {t('settings.bluetooth.stop')}
              </Button>
            ) : (
              <Button variant="contained" onClick={() => run('bluetoothStartPairing')}>
                {t('settings.bluetooth.start')}
              </Button>
            )}
          </Grid>
        </Grid>
      </CardContent>
    </Card>
  );
};

export default SettingsBluetooth;
