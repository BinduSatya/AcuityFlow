import { createTheme } from '@mui/material/styles';

export const theme = createTheme({
  palette: {
    mode: 'light',
    primary: { main: '#20282B', dark: '#101719', light: '#EEF0F0' },
    secondary: { main: '#547B70' },
    background: { default: '#F6F7F5', paper: '#FFFFFF' },
    text: { primary: '#182B35', secondary: '#65757B' },
    divider: '#DDE4E2',
    error: { main: '#B74841' },
    warning: { main: '#A46A26' },
    success: { main: '#3D7962' },
  },
  typography: {
    fontFamily: 'Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
    h4: { fontSize: '2rem', fontWeight: 680, letterSpacing: '-0.045em' },
    h5: { fontSize: '1.45rem', fontWeight: 660, letterSpacing: '-0.035em' },
    h6: { fontSize: '1.05rem', fontWeight: 660, letterSpacing: '-0.02em' },
    subtitle1: { fontWeight: 650 },
    button: { textTransform: 'none', fontWeight: 650 },
  },
  shape: { borderRadius: 0 },
  components: {
    MuiPaper: { styleOverrides: { root: { borderRadius: 0, backgroundImage: 'none' } } },
    MuiCard: { styleOverrides: { root: { border: '1px solid #DDE4E2', boxShadow: 'none' } } },
    MuiCardContent: { styleOverrides: { root: { padding: 24, '&:last-child': { paddingBottom: 24 } } } },
    MuiButton: { styleOverrides: { root: { borderRadius: 0, boxShadow: 'none', minHeight: 38, paddingInline: 16 }, contained: { '&:hover': { boxShadow: 'none' } } } },
    MuiChip: { styleOverrides: { root: { borderRadius: 0, fontWeight: 650 } } },
    MuiOutlinedInput: { styleOverrides: { root: { borderRadius: 0, background: '#fff' }, notchedOutline: { borderColor: '#CCD8D7' } } },
    MuiAlert: { styleOverrides: { root: { borderRadius: 0 } } },
    MuiMenu: { styleOverrides: { paper: { borderRadius: 0, border: '1px solid #DDE4E2' } } },
    MuiTooltip: { styleOverrides: { tooltip: { borderRadius: 0 } } },
  },
});
