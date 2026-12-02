import type { DemoState } from '../domain/types';
import { scopedItems, scopedRisks, sprintTotals } from '../domain/selectors';

export type OverviewResponse = {
  organizationId: 'org-northstar';
  projectId: string;
  permissionScope: string;
  totals: ReturnType<typeof sprintTotals>;
  riskIds: string[];
  workItemKeys: string[];
  cutoff: string;
};

export const mockRepository = {
  async overview(state: DemoState, fail = false): Promise<OverviewResponse> {
    await new Promise(resolve => setTimeout(resolve, 180));
    if (fail) throw new Error('Simulated overview service error. Retry by clearing the demo error state.');
    return {
      organizationId: 'org-northstar',
      projectId: state.projectId,
      permissionScope: state.activeUserId,
      totals: sprintTotals(state),
      riskIds: scopedRisks(state).map(risk => risk.id),
      workItemKeys: scopedItems(state).map(item => item.key),
      cutoff: state.now,
    };
  },
};
