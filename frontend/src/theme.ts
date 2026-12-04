import { createTheme } from '@mui/material/styles';

export function makeTheme(mode: 'light' | 'dark') {
  const dark = mode === 'dark';
  const border = dark ? '#334155' : '#E2E8F0';
  return createTheme({
    palette: {
      mode,
      primary: { main: dark ? '#A5B4FC' : '#4338CA' },
      secondary: { main: dark ? '#C4B5FD' : '#7C3AED' },
      background: { default: dark ? '#0B1120' : '#F8FAFC', paper: dark ? '#151E2F' : '#FFFFFF' },
      text: { primary: dark ? '#F1F5F9' : '#0F172A', secondary: dark ? '#CBD5E1' : '#475569' },
      divider: border,
      error: { main: dark ? '#FCA5A5' : '#B91C1C' },
      warning: { main: dark ? '#FCD34D' : '#B45309' },
      success: { main: dark ? '#86EFAC' : '#15803D' },
      info: { main: dark ? '#93C5FD' : '#1D4ED8' },
    },
    typography: {
      fontFamily: 'Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
      h4: { fontSize: '1.5rem', lineHeight: 1.33, fontWeight: 700 },
      h5: { fontSize: '1.25rem', fontWeight: 700 },
      h6: { fontSize: '1.125rem', lineHeight: 1.33, fontWeight: 700 },
      body1: { fontSize: '0.875rem', lineHeight: 1.5 },
      body2: { fontSize: '0.75rem', lineHeight: 1.4 },
      button: { textTransform: 'none', fontWeight: 650 },
    },
    shape: { borderRadius: 10 },
    components: {
      MuiPaper: { styleOverrides: { root: { backgroundImage: 'none' } } },
      MuiCard: { styleOverrides: { root: { border: `1px solid ${border}`, boxShadow: 'none' } } },
      MuiCardContent: { styleOverrides: { root: { padding: 20, '&:last-child': { paddingBottom: 20 } } } },
      MuiButton: { styleOverrides: { root: { boxShadow: 'none', minHeight: 36 }, contained: { '&:hover': { boxShadow: 'none' } } } },
      MuiOutlinedInput: { styleOverrides: { root: { background: dark ? '#151E2F' : '#FFFFFF' } } },
    },
  });
}
