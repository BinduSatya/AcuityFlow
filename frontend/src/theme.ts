import { createTheme } from '@mui/material/styles';

export const fonts = {
  display: 'Manrope, system-ui, sans-serif',
  body: 'Manrope, system-ui, sans-serif',
  mono: '"IBM Plex Mono", ui-monospace, monospace',
};

export function makeTheme(mode: 'light' | 'dark') {
  const dark = mode === 'dark';
  const border = dark ? '#35445D' : '#D6DFEB';
  const control = dark ? '#788AA7' : '#8292AA';
  const surface = dark ? '#1E293B' : '#FFFFFF';
  const accent = dark ? '#91B1F9' : '#254DB5';
  return createTheme({
    palette: {
      mode,
      primary: { main: accent, contrastText: dark ? '#101B30' : '#FFFFFF' },
      secondary: { main: accent },
      background: { default: dark ? '#101B30' : '#F1F4F9', paper: surface },
      text: { primary: dark ? '#F1F5F9' : '#17243A', secondary: dark ? '#AAB8CD' : '#53647C' },
      divider: border,
      error: { main: dark ? '#FFABB9' : '#A61D38' },
      warning: { main: dark ? '#FFD18A' : '#875006' },
      success: { main: dark ? '#80D9B5' : '#146347' },
      info: { main: dark ? '#A8C7FF' : '#2457A6' },
    },
    typography: {
      fontFamily: fonts.body,
      h3: { fontFamily: fonts.display, fontWeight: 600, letterSpacing: '-0.02em' },
      h4: { fontFamily: fonts.display, fontSize: '1.75rem', lineHeight: 1.3, fontWeight: 600, letterSpacing: '-0.02em' },
      h5: { fontFamily: fonts.display, fontSize: '1.125rem', fontWeight: 600 },
      h6: { fontFamily: fonts.display, fontSize: '1rem', lineHeight: 1.5, fontWeight: 600 },
      subtitle2: { fontWeight: 600, fontSize: '0.875rem' },
      body1: { fontSize: '0.9rem', lineHeight: 1.6 },
      body2: { fontSize: '0.8rem', lineHeight: 1.55 },
      caption: { fontSize: '0.74rem' },
      button: { textTransform: 'none', fontWeight: 600, letterSpacing: 0 },
    },
    shape: { borderRadius: 6 },
    components: {
      MuiPaper: { styleOverrides: { root: { backgroundImage: 'none' } } },
      MuiCard: { styleOverrides: { root: { border: `1px solid ${border}`, boxShadow: 'none', borderRadius: 8 } } },
      MuiCardContent: { styleOverrides: { root: { padding: 20, '&:last-child': { paddingBottom: 20 } } } },
      MuiButton: {
        defaultProps: { disableElevation: true },
        styleOverrides: {
          root: { minHeight: 36, borderRadius: 6, paddingInline: 14 },
          contained: { backgroundImage: 'none' },
          containedPrimary: { '&:hover': { backgroundColor: dark ? '#A9C3FF' : '#1E3F96' } },
          outlined: { borderColor: control },
        },
      },
      MuiChip: { styleOverrides: { root: { borderRadius: 6, fontWeight: 600 } } },
      MuiOutlinedInput: { styleOverrides: { root: { background: surface, borderRadius: 6 }, notchedOutline: { borderColor: control } } },
      MuiAlert: { styleOverrides: { root: { borderRadius: 8, alignItems: 'center' } } },
      MuiTab: { styleOverrides: { root: { textTransform: 'none', fontWeight: 600, minHeight: 44 } } },
      MuiTabs: { styleOverrides: { root: { minHeight: 44 }, indicator: { height: 3, borderRadius: 3 } } },
      MuiLinearProgress: { styleOverrides: { root: { borderRadius: 99, height: 6 }, bar: { borderRadius: 99 } } },
      MuiTooltip: { styleOverrides: { tooltip: { borderRadius: 8, fontSize: 12 } } },
    },
  });
}
