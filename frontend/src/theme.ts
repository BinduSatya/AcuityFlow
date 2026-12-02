import { createTheme } from '@mui/material/styles';

export const theme = createTheme({
  palette: {
    mode: 'light',
    primary: { main: '#5B5BD6', dark: '#4444B8', light: '#EDEDFD' },
    secondary: { main: '#16A394' },
    background: { default: '#F5F7FB', paper: '#FFFFFF' },
    text: { primary: '#172033', secondary: '#667085' },
    divider: '#E6EAF0',
    error: { main: '#D64545' },
    warning: { main: '#E39424' },
    success: { main: '#158466' },
  },
  typography: {
    fontFamily: 'Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
    h4: { fontWeight: 760, letterSpacing: '-0.03em' },
    h5: { fontWeight: 740, letterSpacing: '-0.025em' },
    h6: { fontWeight: 700 },
    button: { textTransform: 'none', fontWeight: 650 },
  },
  shape: { borderRadius: 14 },
  components: {
    MuiButton: { styleOverrides: { root: { borderRadius: 10, boxShadow: 'none' } } },
    MuiCard: { styleOverrides: { root: { border: '1px solid #E8EBF1', boxShadow: '0 1px 2px rgba(16,24,40,.03)' } } },
    MuiChip: { styleOverrides: { root: { fontWeight: 650 } } },
  },
});
