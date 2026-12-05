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
  const [choice, setChoice] = useState<'system' | 'light' | 'dark'>(() => {
    const saved = localStorage.getItem('acuity-color-mode');
    return saved === 'light' || saved === 'dark' ? saved : 'system';
  });
  const [systemDark, setSystemDark] = useState(() => window.matchMedia('(prefers-color-scheme: dark)').matches);
  const mode = choice === 'system' ? systemDark ? 'dark' : 'light' : choice;
  useEffect(() => {
    const change = (event: Event) => setChoice((event as CustomEvent<'system' | 'light' | 'dark'>).detail);
    window.addEventListener('acuity-color-mode', change);
    return () => window.removeEventListener('acuity-color-mode', change);
  }, []);
  useEffect(() => {
    const query = window.matchMedia('(prefers-color-scheme: dark)');
    const update = () => setSystemDark(query.matches);
    query.addEventListener('change', update);
    return () => query.removeEventListener('change', update);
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
