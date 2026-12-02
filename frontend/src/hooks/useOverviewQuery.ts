import { useQuery } from '@tanstack/react-query';
import type { DemoState } from '../domain/types';
import { mockRepository } from '../services/mockRepository';

export function useOverviewQuery(state: DemoState, fail = false) {
  return useQuery({
    queryKey: ['overview', 'org-northstar', state.projectId, state.activeUserId, state.now, state.workItems, state.risks, state.events, fail],
    queryFn: () => mockRepository.overview(state, fail),
    retry: false,
  });
}
