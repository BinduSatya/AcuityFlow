import type { ReactNode } from 'react';
import { Avatar, Box, Button, Card, Chip, Stack, Typography } from '@mui/material';
import OpenInNewRoundedIcon from '@mui/icons-material/OpenInNewRounded';

export function PageHeader({ eyebrow, title, description, actions }: { eyebrow?: string; title: string; description: string; actions?: ReactNode }) {
  return <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ xs: 'flex-start', sm: 'center' }} gap={2} mb={3}>
    <Box>
      {eyebrow && <Typography variant="overline" color="primary.main" fontWeight={800}>{eyebrow}</Typography>}
      <Typography variant="h4">{title}</Typography>
      <Typography color="text.secondary" mt={0.6}>{description}</Typography>
    </Box>
    {actions && <Stack direction="row" gap={1} flexWrap="wrap">{actions}</Stack>}
  </Stack>;
}

export function MetricCard({ label, value, helper, trend, tone = 'primary' }: { label: string; value: string; helper: string; trend: string; tone?: string }) {
  const color = tone === 'success' ? '#158466' : tone === 'warning' ? '#D87A16' : tone === 'secondary' ? '#148B80' : '#5B5BD6';
  return <Card sx={{ p: 2.25, minHeight: 150 }}>
    <Stack direction="row" justifyContent="space-between"><Typography color="text.secondary" fontWeight={650}>{label}</Typography><Box sx={{ width: 9, height: 9, borderRadius: 9, bgcolor: color, mt: .7 }} /></Stack>
    <Typography variant="h4" mt={2}>{value}</Typography>
    <Typography variant="body2" color="text.secondary">{helper}</Typography>
    <Typography variant="caption" sx={{ display: 'block', mt: 1.4, color, fontWeight: 700 }}>{trend}</Typography>
  </Card>;
}

export function StatusChip({ status }: { status: string }) {
  const map: Record<string, { color: string; bg: string }> = {
    Blocked: { color: '#B42318', bg: '#FEECEB' }, High: { color: '#B42318', bg: '#FEECEB' },
    'In progress': { color: '#4B4BB5', bg: '#EEEEFD' }, Review: { color: '#975F0A', bg: '#FFF4D9' }, Medium: { color: '#975F0A', bg: '#FFF4D9' },
    Done: { color: '#08745C', bg: '#E5F7F1' }, Healthy: { color: '#08745C', bg: '#E5F7F1' }, Active: { color: '#08745C', bg: '#E5F7F1' },
  };
  const c = map[status] ?? { color: '#526071', bg: '#EFF2F5' };
  return <Chip label={status} size="small" sx={{ color: c.color, bgcolor: c.bg, border: 0, height: 26 }} />;
}

export function EmptyState({ title, body, action }: { title: string; body: string; action: string }) {
  return <Card sx={{ p: 5, textAlign: 'center' }}><Typography variant="h6">{title}</Typography><Typography color="text.secondary" my={1}>{body}</Typography><Button variant="contained">{action}</Button></Card>;
}

export function Person({ initials, name, sub }: { initials: string; name: string; sub?: string }) {
  return <Stack direction="row" gap={1.2} alignItems="center"><Avatar sx={{ width: 34, height: 34, fontSize: 13, bgcolor: '#E7E7FB', color: '#4B4BB5', fontWeight: 800 }}>{initials}</Avatar><Box><Typography variant="body2" fontWeight={700}>{name}</Typography>{sub && <Typography variant="caption" color="text.secondary">{sub}</Typography>}</Box></Stack>;
}

export function SourceLink({ label }: { label: string }) {
  return <Button size="small" endIcon={<OpenInNewRoundedIcon />} sx={{ px: 0 }}>{label}</Button>;
}
