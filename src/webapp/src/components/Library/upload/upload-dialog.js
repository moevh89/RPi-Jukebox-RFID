import React, { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  Alert,
  Autocomplete,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  LinearProgress,
  List,
  ListItem,
  ListItemText,
  TextField,
  Typography,
} from '@mui/material';

import request from '../../../utils/request';
import { uploadFile } from './upload-file';

const ACCEPTED_TYPES = '.mp3,.m4a,.aac,.ogg,.oga,.opus,.flac,.wav,.wma';

const UploadDialog = ({ open, onClose }) => {
  const { t } = useTranslation();

  const [folders, setFolders] = useState([]);
  const [folder, setFolder] = useState('');
  // [{ file, status: 'pending' | 'uploading' | 'done' | 'error' | 'aborted', progress, message }]
  const [items, setItems] = useState([]);
  const [running, setRunning] = useState(false);
  const [finished, setFinished] = useState(false);
  const abortRequested = useRef(false);

  useEffect(() => {
    if (!open) return;
    const fetchFolders = async () => {
      const { result } = await request('uploadListFolders');
      // Without the list, a folder can still be typed in
      if (Array.isArray(result)) setFolders(result);
    };
    fetchFolders();
  }, [open]);

  const update = (index, changes) => setItems(
    (current) => current.map((item, i) => (i === index ? { ...item, ...changes } : item))
  );

  const handleFilesSelected = (event) => {
    const selected = Array.from(event.target.files || []);
    setItems(selected.map((file) => ({ file, status: 'pending', progress: 0 })));
    setFinished(false);
    // The same files can be chosen again afterwards
    event.target.value = '';
  };

  const handleUpload = async () => {
    abortRequested.current = false;
    setRunning(true);
    setFinished(false);
    for (let index = 0; index < items.length; index += 1) {
      if (abortRequested.current) {
        update(index, { status: 'aborted' });
        continue;
      }
      update(index, { status: 'uploading', progress: 0 });
      try {
        const result = await uploadFile(items[index].file, folder.trim(), {
          onProgress: (progress) => update(index, { progress }),
          isAborted: () => abortRequested.current,
        });
        update(index, result.aborted
          ? { status: 'aborted' }
          : { status: 'done', progress: 1, message: result.filename });
      } catch (error) {
        update(index, { status: 'error', message: error.message });
      }
    }
    setRunning(false);
    setFinished(true);
  };

  const handleCancel = () => {
    if (running) {
      abortRequested.current = true;
    } else {
      onClose();
    }
  };

  const doneCount = items.filter(({ status }) => status === 'done').length;
  const canUpload = !running && folder.trim() !== '' && items.some(({ status }) => status === 'pending');

  return (
    <Dialog open={open} onClose={running ? undefined : onClose} fullWidth maxWidth="sm">
      <DialogTitle>{t('library.upload.title')}</DialogTitle>
      <DialogContent>
        <Autocomplete
          freeSolo
          options={folders}
          inputValue={folder}
          onInputChange={(event, value) => setFolder(value || '')}
          disabled={running}
          renderInput={(params) => (
            <TextField
              {...params}
              label={t('library.upload.folder')}
              helperText={t('library.upload.folder-help')}
              margin="normal"
              fullWidth
            />
          )}
        />
        <Button variant="outlined" component="label" disabled={running} sx={{ marginBottom: 1 }}>
          {t('library.upload.select')}
          <input
            hidden
            multiple
            type="file"
            accept={ACCEPTED_TYPES}
            data-testid="upload-input"
            onChange={handleFilesSelected}
          />
        </Button>
        {items.length === 0 && (
          <Typography variant="body2">{t('library.upload.no-files')}</Typography>
        )}
        <List dense>
          {items.map(({ file, status, progress, message }, index) => (
            <ListItem key={`${file.name}-${index}`} disableGutters sx={{ display: 'block' }}>
              <ListItemText
                primary={file.name}
                secondary={
                  status === 'error' || status === 'done'
                    ? `${t(`library.upload.status.${status}`)}${message ? `: ${message}` : ''}`
                    : t(`library.upload.status.${status}`)
                }
                secondaryTypographyProps={{ color: status === 'error' ? 'error' : undefined }}
              />
              {status === 'uploading' && (
                <Box sx={{ width: '100%' }}>
                  <LinearProgress variant="determinate" value={progress * 100} />
                </Box>
              )}
            </ListItem>
          ))}
        </List>
        {finished && doneCount > 0 && (
          <Alert severity="success">{t('library.upload.done', { count: doneCount })}</Alert>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={handleCancel}>
          {running ? t('library.upload.cancel') : t('library.upload.close')}
        </Button>
        <Button variant="contained" onClick={handleUpload} disabled={!canUpload}>
          {t('library.upload.start')}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

export default UploadDialog;
