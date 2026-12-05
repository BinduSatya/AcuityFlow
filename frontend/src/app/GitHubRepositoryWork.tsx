import { useEffect } from 'react';
import { Accordion, AccordionDetails, AccordionSummary, Alert, Button, Stack, Typography } from '@mui/material';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import { useInfiniteQuery } from '@tanstack/react-query';
import { api } from '../api/client';
import { Panel } from './native';

export const repositoryWorkPath = '/github/repository-work';
export type WorkKind = 'issues' | 'pulls';
type Preview = {
  items: { number: number; title: string; url: string }[];
  error: string | null;
};
type RepositoryWork = { id: number; name: string } & Record<WorkKind, Preview>;
const batchSize = 4;

export default function GitHubRepositoryWork({ login, repositoryIds, onBrowse }: {
  login: string | null;
  repositoryIds: number[];
  onBrowse: (id: number, kind: WorkKind) => void;
}) {
  const work = useInfiniteQuery({
    queryKey: [repositoryWorkPath, login, repositoryIds],
    queryFn: ({ pageParam, signal }) => {
      const params = new URLSearchParams();
      for (const id of repositoryIds.slice(pageParam, pageParam + batchSize)) {
        params.append('repository_id', String(id));
      }
      return api<RepositoryWork[]>(`${repositoryWorkPath}?${params}`, { signal });
    },
    initialPageParam: 0,
    getNextPageParam: (_last, _pages, offset) =>
      offset + batchSize < repositoryIds.length ? offset + batchSize : undefined,
    gcTime: 0,
    refetchOnWindowFocus: false,
  });
  const { fetchNextPage, hasNextPage, isFetching, isSuccess } = work;
  useEffect(() => {
    if (isSuccess && hasNextPage && !isFetching) void fetchNextPage();
  }, [isSuccess, hasNextPage, isFetching, fetchNextPage]);

  const repositories = work.data?.pages.flat() ?? [];
  return <Panel title="Work across GitHub repositories">
    {work.isFetching && <Typography role="status">Loading issues and pull requests for {repositoryIds.length} repositories…</Typography>}
    {work.isError && <Alert severity="error" action={
      <Button onClick={() => void (work.isFetchNextPageError ? fetchNextPage() : work.refetch())}>Retry</Button>
    }>{work.error.message}</Alert>}
    {work.isSuccess && !hasNextPage && repositories.length < repositoryIds.length &&
      <Alert severity="info">Some repository access changed. Refresh repositories to update the list.</Alert>}
    <Stack>
      {repositories.map((repo, index) => <Accordion key={repo.id} defaultExpanded={index === 0} disableGutters>
        <AccordionSummary expandIcon={<ExpandMoreIcon />}>
          <Stack>
            <Typography>{repo.name}</Typography>
            <Typography variant="body2" color="text.secondary">
              {repo.issues.error ? 'Issues unavailable' : `${repo.issues.items.length} recent issues`}
              {' · '}
              {repo.pulls.error ? 'Pull requests unavailable' : `${repo.pulls.items.length} recent pull requests`}
            </Typography>
          </Stack>
        </AccordionSummary>
        <AccordionDetails>
          <Stack direction={{ xs: 'column', md: 'row' }} spacing={3}>
            {(['issues', 'pulls'] as const).map(kind => {
              const label = kind === 'issues' ? 'issues' : 'pull requests';
              const preview = repo[kind];
              return <Stack key={kind} spacing={1} sx={{ flex: 1, minWidth: 0 }}>
                <Typography component="h3" variant="subtitle2">Recent {label}</Typography>
                {preview.error && <Alert severity="warning">{preview.error}</Alert>}
                {preview.items.map(item =>
                  <Button key={item.number} href={item.url} target="_blank" rel="noopener noreferrer"
                    sx={{ alignSelf: 'flex-start', textAlign: 'left' }}>#{item.number} {item.title}</Button>)}
                {!preview.error && !preview.items.length && <Typography variant="body2">No recent {label} found.</Typography>}
                <Button sx={{ alignSelf: 'flex-start' }} onClick={() => onBrowse(repo.id, kind)}>Browse {label}</Button>
              </Stack>;
            })}
          </Stack>
        </AccordionDetails>
      </Accordion>)}
    </Stack>
  </Panel>;
}
