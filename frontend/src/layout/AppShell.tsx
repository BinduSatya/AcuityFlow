import { useState, type ReactNode } from 'react';
import { AppBar, Avatar, Badge, Box, Divider, Drawer, IconButton, List, ListItemButton, ListItemIcon, ListItemText, Menu, MenuItem, Stack, Toolbar, Tooltip, Typography, useMediaQuery } from '@mui/material';
import { useTheme } from '@mui/material/styles';
import { NavLink, useLocation } from 'react-router-dom';
import AutoAwesomeRoundedIcon from '@mui/icons-material/AutoAwesomeRounded';
import DashboardRoundedIcon from '@mui/icons-material/DashboardRounded';
import SpeedRoundedIcon from '@mui/icons-material/SpeedRounded';
import ViewKanbanRoundedIcon from '@mui/icons-material/ViewKanbanRounded';
import GroupsRoundedIcon from '@mui/icons-material/GroupsRounded';
import AssessmentRoundedIcon from '@mui/icons-material/AssessmentRounded';
import ChatBubbleRoundedIcon from '@mui/icons-material/ChatBubbleRounded';
import FactCheckRoundedIcon from '@mui/icons-material/FactCheckRounded';
import CableRoundedIcon from '@mui/icons-material/CableRounded';
import SettingsRoundedIcon from '@mui/icons-material/SettingsRounded';
import NotificationsNoneRoundedIcon from '@mui/icons-material/NotificationsNoneRounded';
import MenuRoundedIcon from '@mui/icons-material/MenuRounded';
import SearchRoundedIcon from '@mui/icons-material/SearchRounded';
import KeyboardArrowDownRoundedIcon from '@mui/icons-material/KeyboardArrowDownRounded';

const drawerWidth = 252;
const routes = [
  { section: 'WORKSPACE', items: [
    { label: 'Overview', path: '/', icon: <DashboardRoundedIcon /> }, { label: 'Sprint cockpit', path: '/sprint', icon: <SpeedRoundedIcon /> },
    { label: 'Work items', path: '/work-items', icon: <ViewKanbanRoundedIcon /> }, { label: 'People', path: '/people', icon: <GroupsRoundedIcon /> }, { label: 'Reports', path: '/reports', icon: <AssessmentRoundedIcon /> },
  ]},
  { section: 'INTELLIGENCE', items: [
    { label: 'Ask Acuity', path: '/assistant', icon: <ChatBubbleRoundedIcon /> }, { label: 'Performance reviews', path: '/reviews', icon: <FactCheckRoundedIcon /> },
  ]},
  { section: 'CONFIGURE', items: [
    { label: 'Integrations', path: '/integrations', icon: <CableRoundedIcon /> }, { label: 'Administration', path: '/admin', icon: <SettingsRoundedIcon /> },
  ]},
];

function Sidebar({ close }: { close?: () => void }) {
  return <Box sx={{ height: '100%', bgcolor: '#0B1324', color: '#F7F8FB', p: 1.5, display: 'flex', flexDirection: 'column' }}>
    <Stack direction="row" alignItems="center" gap={1.2} px={1.2} py={1.3}>
      <Box className="logo-mark"><AutoAwesomeRoundedIcon fontSize="small" /></Box>
      <Box><Typography fontWeight={800} letterSpacing="-.02em">AcuityFlow</Typography><Typography variant="caption" sx={{ color: '#9EA8B9' }}>Engineering intelligence</Typography></Box>
    </Stack>
    <Divider sx={{ borderColor: '#202A3C', my: 1 }} />
    <Box sx={{ overflowY: 'auto', flex: 1 }}>
      {routes.map(group => <Box key={group.section} mt={2}>
        <Typography variant="caption" sx={{ color: '#69778D', fontWeight: 800, px: 1.3, letterSpacing: '.08em' }}>{group.section}</Typography>
        <List dense>{group.items.map(item => <ListItemButton key={item.path} component={NavLink} to={item.path} onClick={close} sx={{ borderRadius: 2, my: .35, color: '#AEB8C8', '&.active': { bgcolor: '#232C52', color: '#FFF' }, '&:hover': { bgcolor: '#182237', color: '#FFF' } }}>
          <ListItemIcon sx={{ minWidth: 38, color: 'inherit', '& svg': { fontSize: 20 } }}>{item.icon}</ListItemIcon><ListItemText primary={item.label} primaryTypographyProps={{ fontSize: 14, fontWeight: 650 }} />
        </ListItemButton>)}</List>
      </Box>)}
    </Box>
    <Box sx={{ border: '1px solid #263249', borderRadius: 2.5, p: 1.3, bgcolor: '#111B2E' }}><Typography variant="caption" sx={{ color: '#9EA8B9' }}>Current sprint</Typography><Typography variant="body2" fontWeight={750}>Sprint 24 · Day 7</Typography><Box className="progress-track" style={{ marginTop: 10, background: '#263249' }}><Box className="progress-value" sx={{ width: '67%' }} /></Box></Box>
  </Box>;
}

export default function AppShell({ children }: { children: ReactNode }) {
  const theme = useTheme(); const mobile = useMediaQuery(theme.breakpoints.down('md')); const location = useLocation();
  const [open, setOpen] = useState(false); const [profile, setProfile] = useState<null | HTMLElement>(null);
  const current = routes.flatMap(g => g.items).find(i => i.path === location.pathname)?.label ?? 'Overview';
  return <Box sx={{ display: 'flex', minHeight: '100vh' }}>
    {mobile ? <Drawer open={open} onClose={() => setOpen(false)} sx={{ '& .MuiDrawer-paper': { width: drawerWidth } }}><Sidebar close={() => setOpen(false)} /></Drawer> : <Drawer variant="permanent" sx={{ width: drawerWidth, '& .MuiDrawer-paper': { width: drawerWidth, border: 0 } }}><Sidebar /></Drawer>}
    <Box sx={{ flex: 1, minWidth: 0 }}>
      <AppBar position="sticky" color="inherit" elevation={0} sx={{ borderBottom: '1px solid', borderColor: 'divider', bgcolor: 'rgba(255,255,255,.92)', backdropFilter: 'blur(12px)' }}>
        <Toolbar sx={{ gap: 1.5 }}>
          {mobile && <IconButton onClick={() => setOpen(true)}><MenuRoundedIcon /></IconButton>}
          <Typography fontWeight={750} sx={{ flex: 1 }}>{current}</Typography>
          <Tooltip title="Search"><IconButton><SearchRoundedIcon /></IconButton></Tooltip>
          <Tooltip title="Notifications"><IconButton><Badge variant="dot" color="error"><NotificationsNoneRoundedIcon /></Badge></IconButton></Tooltip>
          <Stack direction="row" alignItems="center" gap={1} onClick={e => setProfile(e.currentTarget)} sx={{ cursor: 'pointer', ml: .5 }}>
            <Avatar sx={{ width: 34, height: 34, bgcolor: '#5B5BD6', fontSize: 13 }}>AB</Avatar><Box sx={{ display: { xs: 'none', sm: 'block' } }}><Typography variant="body2" fontWeight={750}>Amarnadh</Typography><Typography variant="caption" color="text.secondary">Engineering lead</Typography></Box><KeyboardArrowDownRoundedIcon fontSize="small" />
          </Stack>
          <Menu anchorEl={profile} open={Boolean(profile)} onClose={() => setProfile(null)}><MenuItem>Profile</MenuItem><MenuItem>Preferences</MenuItem><Divider /><MenuItem>Sign out</MenuItem></Menu>
        </Toolbar>
      </AppBar>
      <Box component="main" sx={{ p: { xs: 2, sm: 3, lg: 4 }, maxWidth: 1500, mx: 'auto' }}>{children}</Box>
    </Box>
  </Box>;
}
