import { Alert, Box, Button, Card, CardActionArea, Chip, Stack, Typography } from '@mui/material';
import AlternateEmailOutlinedIcon from '@mui/icons-material/AlternateEmailOutlined';
import ChatOutlinedIcon from '@mui/icons-material/ChatOutlined';
import CloudOutlinedIcon from '@mui/icons-material/CloudOutlined';
import GitHubIcon from '@mui/icons-material/GitHub';
import HubOutlinedIcon from '@mui/icons-material/HubOutlined';
import TagOutlinedIcon from '@mui/icons-material/TagOutlined';
import ArrowForwardOutlinedIcon from '@mui/icons-material/ArrowForwardOutlined';
import { Link } from 'react-router-dom';
import NativeGitHub from './NativeGitHub';
import { Panel, type Actor, type Project } from './native';

const groups = [
  {
    id: 'chat-integrations',
    title: 'Chat integrations',
    providers: [
      { id: 'google-chat', name: 'Google Chat', icon: ChatOutlinedIcon, description: 'Ticket and review notifications, plus answers in direct messages.' },
      { id: 'email', name: 'Email', icon: AlternateEmailOutlinedIcon, description: 'Preview assignment and deadline reminders by email.', preview: true },
      { id: 'slack', name: 'Slack', icon: TagOutlinedIcon, description: 'Preview workspace messages and reminders.', preview: true },
    ],
  },
  {
    id: 'development-integrations',
    title: 'Development integrations',
    providers: [
      { id: 'github', name: 'GitHub', icon: GitHubIcon, description: 'Connect your account, map repositories to projects, and sync issues.' },
      { id: 'jira', name: 'Jira', icon: HubOutlinedIcon, description: 'Preview mapping Jira projects and issues.', preview: true },
      { id: 'azure-devops', name: 'Azure DevOps', icon: CloudOutlinedIcon, description: 'Preview mapping Azure DevOps projects and work items.', preview: true },
    ],
  },
] as const;

const callbackPath = '/api/v2/integrations/google-chat/events';

function GoogleChatSetup() {
  return <Stack spacing={2}>
    <Panel title="Google Chat">
      <Typography>Employees and managers can ask about tickets, pull requests, and pending reviews in a direct message. AcuityFlow also sends assignment and deadline reminders.</Typography>
    </Panel>
    <Panel title="Set up Google Chat">
      <Box component="ol" sx={{ m: 0, pl: 3, '& li + li': { mt: 1.5 }, '& code': { overflowWrap: 'anywhere' } }}>
        <li>In Google Cloud Console, enable the Google Chat API and turn on <strong>Interactive features</strong>.</li>
        <li>Under <strong>Triggers</strong>, choose a common HTTP endpoint. Append <code>{callbackPath}</code> to your public HTTPS API origin. Set <code>GOOGLE_CHAT_ENDPOINT_URL</code> to the exact same URL.</li>
        <li>Save the app configuration. Set <code>GOOGLE_CHAT_INVOKER_EMAIL</code> to the service account email shown under <strong>Connection settings</strong>. For outbound notifications, set <code>GOOGLE_CHAT_SERVICE_ACCOUNT_JSON</code> on the worker using a service account from the same Google Cloud project.</li>
        <li>Under <strong>Visibility</strong>, add your testers. Each person can DM the app <strong>hello</strong> to get their numeric Chat ID. In <code>GOOGLE_CHAT_USERS</code>, map their AcuityFlow email to that ID.</li>
        <li>Apply the backend migrations and recreate the API and worker. In a DM, try <strong>What are my open tickets?</strong></li>
      </Box>
      <Typography variant="body2" color="text.secondary">Configure credentials through your deployment environment. To enable flexible questions, set the Bedrock model, Region, and credentials on the API.</Typography>
      <Button href="https://developers.google.com/workspace/chat/configure-chat-api" target="_blank" rel="noopener noreferrer" variant="outlined" sx={{ alignSelf: 'flex-start' }}>Google Chat setup guide</Button>
    </Panel>
  </Stack>;
}

type Integration = (typeof groups)[number]['providers'][number];
const integrations: Integration[] = groups.flatMap(group => Array.from<Integration>(group.providers));

export default function NativeIntegrations({ actor, project, provider }: { actor: Actor; project?: Project; provider?: string }) {
  if (provider) {
    const selected = integrations.find(item => item.id === provider);
    return <Stack spacing={2}>
      <Button component={Link} to="/integrations" sx={{ alignSelf: 'flex-start' }}>All integrations</Button>
      {!selected ? <Alert severity="warning">This integration is unavailable.</Alert>
        : selected.id === 'github' ? <NativeGitHub actor={actor} project={project} />
        : selected.id === 'google-chat' ? <GoogleChatSetup />
        : <Panel title={selected.name}>
          <Typography>{selected.description}</Typography>
          <Alert severity="info">Integration Coming soon</Alert>
        </Panel>}
    </Stack>;
  }

  return <Stack spacing={3.5}>
    {[
      { id: 'available-integrations', title: 'Available integrations', providers: integrations.filter(item => !('preview' in item)) },
      { id: 'planned-integrations', title: 'Planned integrations', providers: integrations.filter(item => 'preview' in item) },
    ].map(group => (
      <Box component="section" key={group.id} aria-labelledby={group.id}>
        <Typography id={group.id} variant="h6" component="h2" sx={{ mb: 1.5 }}>{group.title}</Typography>
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, minmax(0, 1fr))', lg: 'repeat(3, minmax(0, 1fr))' } }}>
          {group.providers.map(({ id, name, icon: Icon, description, ...providerDetails }) => {
            const preview = 'preview' in providerDetails;
            const content = <Stack spacing={1.5} sx={{ height: '100%' }}>
              <Stack direction="row" spacing={1.5} alignItems="center">
                <Box sx={{ bgcolor: 'action.selected', color: 'primary.main', borderRadius: 1, display: 'grid', placeItems: 'center', width: 40, height: 40, flexShrink: 0 }}><Icon /></Box>
                <Typography variant="subtitle1" component="h3" sx={{ flexGrow: 1, fontWeight: 700 }}>{name}</Typography>
                {preview ? <Chip label="Coming soon" variant="outlined" size="small" /> : <ArrowForwardOutlinedIcon color="action" fontSize="small" />}
              </Stack>
              <Typography variant="body2" color="text.secondary">{description}</Typography>
            </Stack>;
            return <Card key={id} variant="outlined">{preview
              ? <Box sx={{ p: 2.5 }}>{content}</Box>
              : <CardActionArea component={Link} to={'/integrations/' + id} sx={{ height: '100%', p: 2.5 }}>{content}</CardActionArea>}
            </Card>;
          })}
        </Box>
      </Box>
    ))}
  </Stack>;
}
