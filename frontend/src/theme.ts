import { createTheme } from '@mui/material/styles';

export const fonts = {
  display: '"Space Grotesk", Inter, ui-sans-serif, system-ui, sans-serif',
  body: 'Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
  mono: '"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace',
};

export function makeTheme(mode: 'light' | 'dark') {
  const dark = mode === 'dark';
  const border = dark ? '#1F2A3D' : '#E4E8F0';
  const surface = dark ? '#0F1522' : '#FFFFFF';
  return createTheme({
    palette: {
      mode,
      primary: { main: dark ? '#8B8CFF' : '#5B5BF7', contrastText: '#FFFFFF' },
      secondary: { main: dark ? '#22D3EE' : '#0891B2' },
      background: { default: dark ? '#070B14' : '#F5F7FB', paper: surface },
      text: { primary: dark ? '#EEF2FF' : '#0B1222', secondary: dark ? '#A3AEC2' : '#5B6478' },
      divider: border,
      error: { main: dark ? '#FB7185' : '#E11D48' },
      warning: { main: dark ? '#FBBF24' : '#D97706' },
      success: { main: dark ? '#34D399' : '#059669' },
      info: { main: dark ? '#60A5FA' : '#2563EB' },
    },
    typography: {
      fontFamily: fonts.body,
      h3: { fontFamily: fonts.display, fontWeight: 700, letterSpacing: '-0.03em' },
      h4: { fontFamily: fonts.display, fontSize: '1.75rem', lineHeight: 1.2, fontWeight: 700, letterSpacing: '-0.025em' },
      h5: { fontFamily: fonts.display, fontSize: '1.3rem', fontWeight: 600, letterSpacing: '-0.02em' },
      h6: { fontFamily: fonts.display, fontSize: '1.05rem', lineHeight: 1.35, fontWeight: 600, letterSpacing: '-0.01em' },
      subtitle2: { fontWeight: 600, fontSize: '0.875rem' },
      body1: { fontSize: '0.9rem', lineHeight: 1.6 },
      body2: { fontSize: '0.8rem', lineHeight: 1.55 },
      caption: { fontSize: '0.74rem' },
      button: { textTransform: 'none', fontWeight: 600, letterSpacing: 0 },
    },
    shape: { borderRadius: 12 },
    components: {
      MuiPaper: { styleOverrides: { root: { backgroundImage: 'none' } } },
      MuiCard: { styleOverrides: { root: { border: `1px solid ${border}`, boxShadow: dark ? 'none' : '0 1px 2px rgba(15,23,42,.04), 0 8px 24px -12px rgba(15,23,42,.08)', borderRadius: 16 } } },
      MuiCardContent: { styleOverrides: { root: { padding: 24, '&:last-child': { paddingBottom: 24 } } } },
      MuiButton: {
        defaultProps: { disableElevation: true },
        styleOverrides: {
          root: { minHeight: 36, borderRadius: 10, paddingInline: 14 },
          contained: { backgroundImage: dark ? 'linear-gradient(135deg,#8B8CFF,#A78BFA)' : 'linear-gradient(135deg,#5B5BF7,#7C3AED)', color: '#fff', '&:hover': { filter: 'brightness(1.08)' } },
          outlined: { borderColor: border },
        },
      },
      MuiChip: { styleOverrides: { root: { borderRadius: 8, fontWeight: 600 } } },
      MuiOutlinedInput: { styleOverrides: { root: { background: surface, borderRadius: 10 }, notchedOutline: { borderColor: border } } },
      MuiAlert: { styleOverrides: { root: { borderRadius: 12, alignItems: 'center' } } },
      MuiTab: { styleOverrides: { root: { textTransform: 'none', fontWeight: 600, minHeight: 44 } } },
      MuiTabs: { styleOverrides: { root: { minHeight: 44 }, indicator: { height: 3, borderRadius: 3 } } },
      MuiLinearProgress: { styleOverrides: { root: { borderRadius: 99, height: 6 }, bar: { borderRadius: 99 } } },
      MuiTooltip: { styleOverrides: { tooltip: { borderRadius: 8, fontSize: 12 } } },
    },
  });
}
