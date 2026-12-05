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
  Radio,
  RadioGroup,
  Typography,
} from '@mui/material';

import request from '../../utils/request';

const SettingsSecondSwipe = () => {
  const { t } = useTranslation();

  // { option: current option, options: options that can be chosen }
  const [secondSwipe, setSecondSwipe] = useState(undefined);
  const [error, setError] = useState(undefined);

  const run = useCallback(async (command, kwargs) => {
    const { result, error } = await request(command, kwargs);
    if (error) {
      setError(String(error));
      return;
    }
    setError(undefined);
    setSecondSwipe(result);
  }, []);

  useEffect(() => {
    run('getSecondSwipe');
  }, [run]);

  const handleChange = (event) => run('setSecondSwipe', { option: event.target.value });

  const { option, options = [] } = secondSwipe || {};
  // The config file allows more options than can be chosen here (e.g. a custom action)
  const isOther = secondSwipe && !options.includes(option);

  return (
    <Card>
      <CardHeader
        title={t('settings.secondswipe.title')}
        subheader={t('settings.secondswipe.description')}
      />
      <Divider />
      <CardContent>
        <Grid container direction="column">
          {error && (
            <Grid item>
              <Alert severity="error" onClose={() => setError(undefined)}>{error}</Alert>
            </Grid>
          )}
          {!secondSwipe && !error && (
            <Grid item>
              <Typography>{t('general.loading')}</Typography>
            </Grid>
          )}
          {secondSwipe && (
            <Grid item>
              <RadioGroup
                aria-label={t('settings.secondswipe.title')}
                name="second-swipe"
                value={isOther ? '' : option}
                onChange={handleChange}
              >
                {options.map((value) => (
                  <FormControlLabel
                    key={value}
                    value={value}
                    control={<Radio />}
                    label={t(`settings.secondswipe.${value}`)}
                  />
                ))}
              </RadioGroup>
              {isOther && (
                <Typography variant="body2" sx={{ marginTop: 1 }}>
                  {t('settings.secondswipe.other', { option })}
                </Typography>
              )}
            </Grid>
          )}
        </Grid>
      </CardContent>
    </Card>
  );
};

export default SettingsSecondSwipe;
