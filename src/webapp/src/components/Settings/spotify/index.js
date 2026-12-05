import React, { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  Alert,
  Button,
  Card,
  CardContent,
  CardHeader,
  Chip,
  Divider,
  Grid,
  Switch,
  TextField,
  Typography,
} from '@mui/material';

import request from '../../../utils/request';

const STATE_COLORS = {
  ready: 'success',
  login_required: 'warning',
  no_client_id: 'warning',
  unavailable: 'error',
  disabled: 'default',
};

const SettingsSpotify = () => {
  const { t } = useTranslation();

  const [status, setStatus] = useState(undefined);
  const [error, setError] = useState(undefined);
  const [clientId, setClientId] = useState('');
  const [loginUrl, setLoginUrl] = useState(undefined);
  const [redirectedUrl, setRedirectedUrl] = useState('');

  // Run a request. Its result is the new status, if the command returns one
  const run = useCallback(async (command, kwargs, { returnsStatus = true } = {}) => {
    const { result, error } = await request(command, kwargs);
    if (error) {
      setError(String(error));
      return undefined;
    }
    setError(undefined);
    if (returnsStatus) {
      setStatus(result);
    }
    return result;
  }, []);

  useEffect(() => {
    const load = async () => {
      const result = await run('spotifyStatus');
      if (result) {
        setClientId(result.client_id);
      }
    };
    load();
  }, [run]);

  if (!status) {
    return (
      <Card>
        <CardHeader title={t('settings.spotify.title')} />
        <Divider />
        <CardContent>
          {error
            ? <Alert severity="error">{error}</Alert>
            : <Typography>{t('settings.spotify.loading')}</Typography>}
        </CardContent>
      </Card>
    );
  }

  const { enabled, state, reason, device_name, device_found, redirect_uri } = status;
  const clientIdChanged = clientId.trim() !== status.client_id;
  const canLogin = enabled && status.client_id && state !== 'unavailable';

  const handleEnable = (event) => run('spotifySetSettings', { enable: event.target.checked });

  const handleSaveClientId = async () => {
    setLoginUrl(undefined);
    await run('spotifySetSettings', { client_id: clientId.trim() });
  };

  const handleStartLogin = async () => {
    const url = await run('spotifyStartLogin', {}, { returnsStatus: false });
    if (url) {
      setLoginUrl(url);
      setRedirectedUrl('');
    }
  };

  const handleFinishLogin = async () => {
    const result = await run('spotifyFinishLogin', { redirected_url: redirectedUrl.trim() });
    if (result) {
      setLoginUrl(undefined);
      setRedirectedUrl('');
    }
  };

  const handleLogout = async () => {
    setLoginUrl(undefined);
    await run('spotifyLogout');
  };

  return (
    <Card>
      <CardHeader
        title={t('settings.spotify.title')}
        subheader={t('settings.spotify.description')}
        action={
          <Chip
            label={t(`settings.spotify.state.${state}`)}
            color={STATE_COLORS[state] || 'default'}
            size="small"
          />
        }
      />
      <Divider />
      <CardContent>
        <Grid container direction="column" spacing={2}>
          {error && (
            <Grid item>
              <Alert severity="error" onClose={() => setError(undefined)}>{error}</Alert>
            </Grid>
          )}
          {state === 'unavailable' && (
            <Grid item>
              <Alert severity="error">{reason}</Alert>
            </Grid>
          )}

          <Grid item container direction="row" justifyContent="space-between" alignItems="center">
            <Typography>{t('settings.spotify.enable')}</Typography>
            <Switch
              checked={enabled}
              onChange={handleEnable}
              inputProps={{ 'aria-label': t('settings.spotify.enable') }}
            />
          </Grid>

          <Grid item>
            <TextField
              fullWidth
              size="small"
              label={t('settings.spotify.client-id')}
              value={clientId}
              onChange={(event) => setClientId(event.target.value)}
              helperText={t('settings.spotify.client-id-help', { redirectUri: redirect_uri })}
              inputProps={{ autoCapitalize: 'none', autoCorrect: 'off', spellCheck: false }}
            />
            <Button
              sx={{ marginTop: 1 }}
              variant="outlined"
              disabled={!clientIdChanged}
              onClick={handleSaveClientId}
            >
              {t('settings.spotify.save')}
            </Button>
            {clientIdChanged && status.client_id && (
              <Typography variant="body2" sx={{ marginTop: 1 }}>
                {t('settings.spotify.client-id-changed')}
              </Typography>
            )}
          </Grid>

          {canLogin && (
            <Grid item>
              <Typography variant="subtitle2" gutterBottom>{t('settings.spotify.login.title')}</Typography>
              {state === 'ready' && (
                <Button variant="outlined" onClick={handleLogout}>
                  {t('settings.spotify.login.logout')}
                </Button>
              )}
              {state === 'login_required' && !loginUrl && (
                <Button variant="contained" onClick={handleStartLogin}>
                  {t('settings.spotify.login.start')}
                </Button>
              )}
              {loginUrl && (
                <Grid container direction="column" spacing={1}>
                  <Grid item>
                    <Typography variant="body2">{t('settings.spotify.login.step-open')}</Typography>
                    <Button
                      sx={{ marginTop: 1 }}
                      variant="contained"
                      component="a"
                      href={loginUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {t('settings.spotify.login.open')}
                    </Button>
                  </Grid>
                  <Grid item>
                    <Typography variant="body2">
                      {t('settings.spotify.login.step-paste', { redirectUri: redirect_uri })}
                    </Typography>
                    <TextField
                      sx={{ marginTop: 1 }}
                      fullWidth
                      size="small"
                      label={t('settings.spotify.login.address')}
                      value={redirectedUrl}
                      onChange={(event) => setRedirectedUrl(event.target.value)}
                      inputProps={{ autoCapitalize: 'none', autoCorrect: 'off', spellCheck: false }}
                    />
                    <Button
                      sx={{ marginTop: 1 }}
                      variant="contained"
                      disabled={!redirectedUrl.trim()}
                      onClick={handleFinishLogin}
                    >
                      {t('settings.spotify.login.finish')}
                    </Button>
                  </Grid>
                </Grid>
              )}
            </Grid>
          )}

          {state === 'ready' && (
            <Grid item>
              <Typography variant="body2">
                {t('settings.spotify.device', { name: device_name })}
                {' '}
                {device_found === true && t('settings.spotify.device-found')}
                {device_found === false && t('settings.spotify.device-not-found')}
              </Typography>
            </Grid>
          )}
        </Grid>
      </CardContent>
    </Card>
  );
};

export default SettingsSpotify;
