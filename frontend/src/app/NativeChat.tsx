import { Alert, Box, Button, Chip, CircularProgress, Stack, TextField, Typography } from '@mui/material';
import ChatBubbleOutlineRoundedIcon from '@mui/icons-material/ChatBubbleOutlineRounded';
import OpenInNewRoundedIcon from '@mui/icons-material/OpenInNewRounded';
import SendRoundedIcon from '@mui/icons-material/SendRounded';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import { type Project, Panel } from './native';

type Source = { id: string; kind: 'ticket' | 'sprint'; title: string; status: string };
type Answer = { answer: string; sources: Source[] };
export type ChatTurn = Answer & { question: string };

const suggestions = [
  'Which tickets are blocked?',
  'How many tickets are assigned to me?',
  'What is the current sprint?',
];

export default function NativeChat({ project, turns, onAnswer, onClear }: {
  project: Project;
  turns: ChatTurn[];
  onAnswer: (turn: ChatTurn) => void;
  onClear: () => void;
}) {
  const [draft, setDraft] = useState('');
  const [pending, setPending] = useState('');
  const [error, setError] = useState('');
  const controller = useRef<AbortController | null>(null);
  const transcript = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => {
    const log = transcript.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [turns, pending]);

  async function send(text: string) {
    const question = text.trim();
    if (!question || controller.current) return;
    const request = new AbortController();
    controller.current = request;
    setError('');
    setPending(question);
    setDraft('');
    try {
      const result = await api<Answer>(`/projects/${project.id}/chat`, {
        method: 'POST', signal: request.signal,
        body: JSON.stringify({ question, previous_question: turns.at(-1)?.question }),
      });
      if (!request.signal.aborted) onAnswer({ question, ...result });
    } catch (failure) {
      if (request.signal.aborted) return;
      setDraft(question);
      setError(failure instanceof Error ? failure.message : 'Could not send the question.');
    } finally {
      if (!request.signal.aborted) {
        controller.current = null;
        setPending('');
      }
    }
  }

  return <Panel title={project.name} icon={ChatBubbleOutlineRoundedIcon}
    action={turns.length > 0 && <Button size="small" onClick={() => { onClear(); setError(''); input.current?.focus(); }} disabled={!!pending}>New chat</Button>}>
    <Stack spacing={2.5}>
      <Box className="chat-transcript" role="log" aria-label="Conversation" ref={transcript} aria-busy={!!pending}>
        {!turns.length && !pending && <Stack spacing={2} alignItems="flex-start" className="chat-start">
          <Typography variant="h6">What would you like to know?</Typography>
          <Stack direction="row" flexWrap="wrap" useFlexGap gap={1}>
            {suggestions.map(question => <Chip key={question} label={question} variant="outlined" onClick={() => void send(question)} />)}
          </Stack>
        </Stack>}
        {turns.map((turn, index) => <Stack key={index} spacing={1.5} className="chat-turn">
          <Typography className="chat-question"><span className="visually-hidden">You: </span>{turn.question}</Typography>
          <div className="chat-answer">
            <Typography className="chat-answer-text"><span className="visually-hidden">Chat: </span>{turn.answer}</Typography>
            {turn.sources.length > 0 && <Stack component="nav" aria-label="Sources" direction="row" gap={0.75} flexWrap="wrap" sx={{ mt: 1.5 }}>
              {turn.sources.map(source => <Chip key={source.id} size="small" label={source.title} title={source.title}
                component={Link} clickable icon={<OpenInNewRoundedIcon />}
                to={source.kind === 'ticket' ? `/work-items/${source.id}` : `/sprints?sprint=${source.id}`} />)}
            </Stack>}
          </div>
        </Stack>)}
        {pending && <Stack spacing={1.5} className="chat-turn">
          <Typography className="chat-question"><span className="visually-hidden">You: </span>{pending}</Typography>
          <Stack direction="row" spacing={1} alignItems="center" className="chat-answer" role="status">
            <CircularProgress size={16} aria-hidden="true" />
            <Typography variant="body2">Checking project records…</Typography>
          </Stack>
        </Stack>}
      </Box>
      {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
      <Stack component="form" direction="row" alignItems="flex-end" spacing={1.25}
        onSubmit={event => { event.preventDefault(); void send(draft); }}>
        <TextField fullWidth multiline minRows={1} maxRows={4} size="small" label="Ask about this project"
          inputRef={input} value={draft} onChange={event => setDraft(event.target.value)}
          slotProps={{ htmlInput: { maxLength: 1500 } }}
          onKeyDown={event => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              void send(draft);
            }
          }} />
        <Button type="submit" variant="contained" endIcon={<SendRoundedIcon />} disabled={!draft.trim() || !!pending}>Send</Button>
      </Stack>
    </Stack>
  </Panel>;
}
