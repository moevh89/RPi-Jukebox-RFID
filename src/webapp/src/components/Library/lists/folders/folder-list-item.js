import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  Box,
  IconButton,
  ListItem,
  ListItemButton,
  ListItemText,
} from '@mui/material';

import NavigateNextIcon from '@mui/icons-material/NavigateNext';
import TuneIcon from '@mui/icons-material/Tune';

import request from '../../../../utils/request';
import FolderLink from './folder-link';
import FolderSettingsDialog from './folder-settings-dialog';
import FolderTypeAvatar from './folder-type-avatar';

const FolderListItem = ({
  folder,
  isSelecting,
  registerMusicToCard,
}) => {
  const { t } = useTranslation();
  const { type, name, relpath } = folder;
  const [settingsOpen, setSettingsOpen] = useState(false);

  const playItem = () => {
    switch(type) {
      case 'directory': return request('play_folder', { folder: relpath, recursive: true });
      case 'file': return request('play_single', { song_url: relpath });
      // TODO: Add missing Podcast
      // TODO: Add missing Stream
      default: return;
    }
  }

  const registerItemToCard = () => {
    switch(type) {
      case 'directory': return registerMusicToCard('play_folder', { folder: relpath, recursive: true });
      case 'file': return registerMusicToCard('play_single', { song_url: relpath });
      // TODO: Add missing Podcast
      // TODO: Add missing Stream
      default: return;
    }
  }

  return (
    <ListItem
      disablePadding
      secondaryAction={
        type === 'directory'
          ? <Box>
              <IconButton
                onClick={() => setSettingsOpen(true)}
                aria-label={t('library.folders.settings.settings-label')}
              >
                <TuneIcon />
              </IconButton>
              <IconButton
                component={FolderLink}
                data={{ dir: relpath }}
                edge="end"
                aria-label={t('library.folders.show-folder-content')}
              >
                <NavigateNextIcon />
              </IconButton>
            </Box>
          : undefined
      }
    >
      <ListItemButton
        sx={type === 'directory' ? { paddingRight: '96px' } : undefined}
        onClick={() => (isSelecting ? registerItemToCard() : playItem())}
      >
        <FolderTypeAvatar type={type} />
        <ListItemText primary={name} />
      </ListItemButton>
      {type === 'directory' &&
        <FolderSettingsDialog
          folder={relpath}
          open={settingsOpen}
          onClose={() => setSettingsOpen(false)}
        />
      }
    </ListItem>
  );
}

export default FolderListItem;
