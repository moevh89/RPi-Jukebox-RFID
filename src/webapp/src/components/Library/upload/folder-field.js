import React, { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Autocomplete, TextField } from '@mui/material';

import request from '../../../utils/request';

/**
 * Input for a folder of the music library: choose an existing one or type a new name
 */
const FolderField = ({ value, onChange, disabled = false }) => {
  const { t } = useTranslation();
  const [folders, setFolders] = useState([]);

  useEffect(() => {
    const fetchFolders = async () => {
      const { result } = await request('uploadListFolders');
      // Without the list, a folder can still be typed in
      if (Array.isArray(result)) setFolders(result);
    };
    fetchFolders();
  }, []);

  return (
    <Autocomplete
      freeSolo
      options={folders}
      inputValue={value}
      onInputChange={(event, newValue) => onChange(newValue || '')}
      disabled={disabled}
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
  );
};

export default FolderField;
