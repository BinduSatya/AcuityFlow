import { createTheme } from '@mui/material/styles';

export const fonts = {
  display: '"IBM Plex Sans", system-ui, sans-serif',
  body: '"IBM Plex Sans", system-ui, sans-serif',
  mono: '"IBM Plex Mono", ui-monospace, monospace',
};

export function makeTheme(mode: 'light' | 'dark') {
  const dark = mode === 'dark';
  const border = dark ? '#35434A' : '#D6DDD9';
  const control = dark ? '#71848C' : '#788780';
  const surface = dark ? '#20292F' : '#FFFFFF';
  const accent = dark ? '#65D6C0' : '#086B63';
  return createTheme({
    palette: {
      mode,
      primary: { main: accent, contrastText: dark ? '#102722' : '#FFFFFF' },
      secondary: { main: accent },
      background: { default: dark ? '#141B20' : '#F3F4F0', paper: surface },
      text: { primary: dark ? '#EDF3F4' : '#17252B', secondary: dark ? '#B9C7CC' : '#46565E' },
      divider: border,
      error: { main: dark ? '#FFB1BC' : '#A1263D' },
      warning: { main: dark ? '#FFD18B' : '#84510A' },
      success: { main: dark ? '#A1E6B3' : '#23643B' },
      info: { main: dark ? '#A6D0FF' : '#18568C' },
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
          containedPrimary: { '&:hover': { backgroundColor: dark ? '#8CE6D4' : '#07554F' } },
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
