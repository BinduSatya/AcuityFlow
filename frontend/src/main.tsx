import React, { useEffect, useState } from 'react';
import ReactDOM from 'react-dom/client';
import { HashRouter } from 'react-router-dom';
import { CssBaseline, ThemeProvider } from '@mui/material';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import LiveWorkspace from './app/LiveWorkspace';
import { makeTheme } from './theme';
import './styles.css';

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });

function App() {
  const [mode, setMode] = useState<'light' | 'dark'>(() => {
    const saved = localStorage.getItem('acuity-color-mode');
    return saved === 'light' || saved === 'dark' ? saved : window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  });
  useEffect(() => {
    const change = (event: Event) => setMode((event as CustomEvent<'light' | 'dark'>).detail);
    window.addEventListener('acuity-color-mode', change);
    return () => window.removeEventListener('acuity-color-mode', change);
  }, []);
  useEffect(() => { document.documentElement.dataset.theme = mode; }, [mode]);
  return <ThemeProvider theme={makeTheme(mode)}><CssBaseline />
    <QueryClientProvider client={queryClient}><HashRouter><LiveWorkspace /></HashRouter></QueryClientProvider>
  </ThemeProvider>;
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
