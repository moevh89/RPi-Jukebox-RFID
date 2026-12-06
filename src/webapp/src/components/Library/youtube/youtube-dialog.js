import React, { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  LinearProgress,
  TextField,
  Typography,
} from '@mui/material';

import request from '../../../utils/request';
import FolderField from '../upload/folder-field';

// Milliseconds between status requests while a conversion runs
export const POLL_INTERVAL_MS = 1500;

const isRunning = (job) => job?.state === 'downloading' || job?.state === 'converting';
const errorText = (error) => (error && error.message) || String(error);

const YoutubeDialog = ({ open, onClose }) => {
  const { t } = useTranslation();

  const [info, setInfo] = useState(undefined);
  const [url, setUrl] = useState('');
  const [folder, setFolder] = useState('');
  // The conversion that is shown: { id, state, percent, title, filename, folder, error }
  const [job, setJob] = useState(undefined);
  const [error, setError] = useState(undefined);

  // On opening: can it work here, and is a conversion still running from before?
  useEffect(() => {
    if (!open) return;
    const load = async () => {
      const { result: infoResult } = await request('youtubeInfo');
      if (infoResult) setInfo(infoResult);
      const { result: latest } = await request('youtubeStatus');
      if (isRunning(latest)) setJob(latest);
    };
    load();
  }, [open]);

  // While a conversion runs, follow it. Closing the dialog does not stop it
  const jobId = job?.id;
  const running = isRunning(job);
  useEffect(() => {
    if (!open || !running) return undefined;
    const interval = setInterval(async () => {
      const { result, error: pollError } = await request('youtubeStatus', { job_id: jobId });
      if (pollError) {
        setError(errorText(pollError));
        return;
      }
      setJob(result);
    }, POLL_INTERVAL_MS);
    return () => clearInterval(interval);
  }, [open, running, jobId]);

  const handleStart = async () => {
    setError(undefined);
    const { result, error: startError } = await request('youtubeStart', { url: url.trim(), folder: folder.trim() });
    if (startError) {
      setError(errorText(startError));
      return;
    }
    setJob(result);
  };

  const handleCancel = async () => {
    const { result, error: cancelError } = await request('youtubeCancel', { job_id: jobId });
    if (cancelError) {
      setError(errorText(cancelError));
      return;
    }
    setJob(result);
  };

  const unavailable = info && !info.available;
  const canStart = !running && !unavailable && url.trim() !== '' && folder.trim() !== '';
  const converting = job?.state === 'converting';

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{t('library.youtube.title')}</DialogTitle>
      <DialogContent>
        {unavailable && (
          <Alert severity="warning" sx={{ marginBottom: 1 }}>
            {!info.ytdlp ? t('library.youtube.no-ytdlp') : t('library.youtube.no-ffmpeg')}
          </Alert>
        )}
        <Typography variant="body2" color="text.secondary">
          {t('library.youtube.description', { format: info?.format?.toUpperCase() || 'MP3' })}
        </Typography>
        <TextField
          label={t('library.youtube.link')}
          value={url}
          onChange={(event) => setUrl(event.target.value)}
          disabled={running}
          margin="normal"
          fullWidth
          autoFocus
        />
        <FolderField value={folder} onChange={setFolder} disabled={running} />
        {running && (
          <>
            <Typography sx={{ marginTop: 1 }}>
              {converting ? t('library.youtube.converting') : t('library.youtube.downloading')}
              {job.title ? `: ${job.title}` : ''}
            </Typography>
            {converting
              ? <LinearProgress />
              : <LinearProgress variant="determinate" value={job.percent || 0} />}
            <Typography variant="body2" color="text.secondary" sx={{ marginTop: 1 }}>
              {t('library.youtube.background')}
            </Typography>
          </>
        )}
        {job?.state === 'done' && (
          <Alert severity="success" sx={{ marginTop: 1 }}>
            {t('library.youtube.done', { filename: job.filename, folder: job.folder })}
          </Alert>
        )}
        {job?.state === 'cancelled' && (
          <Alert severity="info" sx={{ marginTop: 1 }}>{t('library.youtube.cancelled')}</Alert>
        )}
        {job?.state === 'error' && (
          <Alert severity="error" sx={{ marginTop: 1 }}>
            {t('library.youtube.failed', { error: job.error })}
          </Alert>
        )}
        {error && (
          <Alert severity="error" sx={{ marginTop: 1 }} onClose={() => setError(undefined)}>{error}</Alert>
        )}
        <Typography variant="caption" color="text.secondary" component="p" sx={{ marginTop: 2 }}>
          {t('library.youtube.rights')}
        </Typography>
      </DialogContent>
      <DialogActions>
        {running && <Button onClick={handleCancel}>{t('library.youtube.cancel')}</Button>}
        <Button onClick={onClose}>{t('library.youtube.close')}</Button>
        <Button variant="contained" onClick={handleStart} disabled={!canStart}>
          {t('library.youtube.start')}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

export default YoutubeDialog;
