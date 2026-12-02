import type { DemoState } from './types';

export const scopedItems = (state: DemoState) => state.workItems.filter(item => item.projectId === state.projectId);
export const scopedRisks = (state: DemoState) => state.risks.filter(risk => risk.projectId === state.projectId && risk.state !== 'Dismissed');
export const sprintTotals = (state: DemoState) => {
  const items = scopedItems(state);
  return {
    items: items.length,
    planned: items.reduce((total, item) => total + item.points, 0),
    completed: items.filter(item => item.status === 'Done').reduce((total, item) => total + item.points, 0),
    blocked: items.filter(item => item.status === 'Blocked').length,
  };
};
