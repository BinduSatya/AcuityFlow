import { createContext, useContext, useMemo, useState, type ReactNode } from 'react';
import { DEMO_NOW, githubEvents, initialState, person } from './demo';
import type { DemoState, Risk } from '../domain/types';
import { scopedItems, scopedRisks, sprintTotals } from '../domain/selectors';

type Store = { state:DemoState; update:(fn:(s:DemoState)=>DemoState)=>void; reset:()=>void; applyEvent:(id:string)=>string; retryEvent:()=>void; failTeams:()=>void; advanceTime:()=>void; riskAction:(id:string,action:Risk['state'],detail?:string)=>void };
const Context = createContext<Store | null>(null);
const clone = (s:DemoState):DemoState => structuredClone(s);
export function DemoProvider({children}:{children:ReactNode}) {
 const [state,setState] = useState<DemoState>(initialState);
 const update = (fn:(s:DemoState)=>DemoState) => setState(s=>fn(clone(s)));
 const reset=()=>setState(initialState());
 const applyEvent=(id:string):string=>{
  if(state.events.some(e=>e.id===id)) {
   update(s=>{s.deliveries.unshift({id:`suppressed-${s.deliveries.length}`,policy:'pol-critical',recipient:person('usr-amarnadh'),channel:'None',status:'Suppressed',detail:`${id} replayed within deduplication window; no business state applied`,at:s.now});return s});
   return 'Duplicate delivery suppressed';
  }
  const event=githubEvents.find(e=>e.id===id); if(!event)return 'Unknown event';
  update(s=>{
   const failed=id==='gh-del-005';
   s.events.unshift({id,title:event.title,state:failed?'Failed':'Processed',at:s.now});
   if(failed){s.githubHealth='Warning';s.audit.unshift('Webhook processing failed; business state remains unchanged');return s}
   const item=s.workItems.find(w=>w.key===event.itemKey);
   if(item){item.history.unshift(`${event.title} · ${s.now}`)}
   if(id==='gh-del-001'){
    if(item)item.checks='Failed · simulated check run';
    const risk=s.risks.find(r=>r.id==='risk-sso')!;risk.severity='High';risk.evidence.push('PR #41 · failed CI check · https://github.com/northstar/acuityflow/pull/41');
    s.notifications.unshift({id:'notice-sso',title:'High delivery risk · AF-128',status:'Proposed',projectId:'prj-acuity'});
    s.deliveries.unshift({id:'delivery-critical',policy:'pol-critical',recipient:person('usr-amarnadh'),channel:'Teams direct message',status:'Delivered',detail:'Simulated receipt · AF-128 high risk; email fallback available',at:s.now});
   }
   if(id==='gh-del-002' && item){item.pr='#42 · Approved';item.checks='Review approved; Jira item remains In progress'}
   if(id==='gh-del-003' && item){item.pr='#44 · Merged';item.history.unshift('Suggestion: check whether the Jira ticket needs an update. Jira status remains In review.')}
   if(id==='gh-del-004')s.risks.push({id:'risk-pilot',projectId:'prj-acuity',title:'Pilot environment deployment failed',severity:'High',ownerId:'usr-amarnadh',milestoneId:'mil-pilot',evidence:['Pilot deployment · https://github.com/northstar/acuityflow/actions'],detected:s.now,state:'Open'});
   s.activities.unshift({id,projectId:'prj-acuity',title:event.title,detail:event.itemKey?`${event.itemKey} · demo webhook projection`:'Pilot release · demo webhook projection',at:s.now,itemKey:event.itemKey||undefined,url:event.itemKey?`https://github.com/northstar/acuityflow/pull/${id==='gh-del-001'?41:id==='gh-del-002'?42:44}`:undefined});
   s.audit.unshift(`${event.title} processed locally at ${s.now}`);
   return s;
  });return id==='gh-del-005'?'Webhook failed; retry available':'Event processed locally';
 };
 const retryEvent=()=>update(s=>{const e=s.events.find(e=>e.id==='gh-del-005');if(e){e.state='Processed';s.githubHealth='Healthy';s.audit.unshift('gh-del-005 retry succeeded; no provider state changed')}return s});
 const failTeams=()=>update(s=>{const existing=s.deliveries.find(d=>d.id==='delivery-critical');if(!existing)return s;existing.status='Failed';existing.detail='Simulated terminal Teams failure';s.deliveries.unshift({id:'retry-critical',policy:'pol-critical',recipient:person('usr-amarnadh'),channel:'Teams direct message',status:'Retried',detail:'Two attempts failed before fallback',at:s.now},{id:'fallback-critical',policy:'pol-critical',recipient:person('usr-amarnadh'),channel:'Email',status:'Fallback delivered',detail:'Simulated email receipt; primary delivery did not succeed',at:s.now});return s});
 const advanceTime=()=>update(s=>{s.now='2026-12-02T17:30:00+05:30';if(!s.deliveries.some(d=>d.id==='daily-brief')){s.deliveries.unshift({id:'daily-brief',policy:'pol-daily',recipient:'Platform Engineering project space',channel:'Google Chat project space',status:'Queued',detail:'Daily Sprint 24 brief · simulated scheduled delivery',at:s.now});s.notifications.unshift({id:'daily-brief',title:'Daily Sprint 24 brief ready',status:'Queued',projectId:'prj-acuity'})}return s});
 const riskAction=(id:string,action:Risk['state'],detail?:string)=>update(s=>{const r=s.risks.find(r=>r.id===id);if(r){r.state=action;r.reason=detail;s.audit.unshift(`${person(s.activeUserId)} ${action.toLowerCase()} ${id}${detail?`: ${detail}`:''} at ${s.now}`)}return s});
 const value=useMemo(()=>({state,update,reset,applyEvent,retryEvent,failTeams,advanceTime,riskAction}),[state]);
 return <Context.Provider value={value}>{children}</Context.Provider>;
}
export const useDemo=()=>{const v=useContext(Context);if(!v)throw Error('DemoProvider missing');return v};
export { scopedItems, scopedRisks, sprintTotals };
export const canManageProject=(id:string)=>id==='usr-amarnadh'||id==='usr-ravi';
export const canManageTemplates=(id:string)=>id==='usr-kavya';
export const canSeeReview=(id:string)=>['usr-maya','usr-nisha','usr-kavya'].includes(id);
export const initialClock=DEMO_NOW;
