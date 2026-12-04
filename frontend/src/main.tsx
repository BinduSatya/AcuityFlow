import React from 'react';
import ReactDOM from 'react-dom/client';
import { HashRouter } from 'react-router-dom';
import { Alert, Box, CssBaseline, ThemeProvider } from '@mui/material';
import LiveWorkspace from './app/LiveWorkspace';
import { env } from './config/env';
import { theme } from './theme';
import './styles.css';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ThemeProvider theme={theme}>
      <CssBaseline />
      {env.validationError ? <Box component="main" sx={{ maxWidth: 620, mx: 'auto', mt: 8, p: 2 }}><Alert severity="error">{env.validationError}</Alert></Box> : <HashRouter><LiveWorkspace /></HashRouter>}
    </ThemeProvider>
  </React.StrictMode>,
);
