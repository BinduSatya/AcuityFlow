#!/usr/bin/env python3
"""Build a deterministic Phase 2 fixture from the supplied Jira CSV, locally only.
No network, database mutation, or application imports. Python 3.10+.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, re, uuid
from collections import Counter, defaultdict
from datetime import datetime, date, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
NS = uuid.UUID('e1ca9ef0-26b1-49ab-8dd0-3d4170a406d4')
DATASET = 'jira-grr-phase2-demo-v1'
BEGIN = '2026-01-01T00:00:00+00:00'
AS_OF = '2026-12-05T00:00:00+00:00'
HANDOVER = '2026-10-01T00:00:00+00:00'
REVOKED = '2026-11-20T00:00:00+00:00'
ORDER = ['people.org_units','people.users','people.user_roles','people.projects',
         'people.memberships','integration.connections','integration.external_identities',
         'work.sprints','work.work_items','work.work_assignments','work.sprint_items',
         'work.work_comments','work.work_links','work.work_entries',
         'integration.external_records','ops.history']
STATUS = {'Done':'done','To Do':'todo','In Progress':'in_progress','Withdraw':'withdrawn'}
# Synthetic project split by original Jira parent keys; source project stays in provenance.
PROJECT_A_PARENTS = {'GRR-49','GRR-48'}
# These are demo schedules, NOT exported Jira sprint dates or event histories.
SCHEDULE = {
    'Scope definition / Requirement': ('2026-09-01','2026-09-14','closed'),
    'Sprint 2': ('2026-09-15','2026-09-28','closed'),
    'Sprint 3': ('2026-09-29','2026-10-12','closed'),
    'Sprint 4': ('2026-10-13','2026-11-10','closed'),
    'Sprint 5': ('2026-11-11','2026-11-24','closed'),
    'Sprint 6': ('2026-11-25','2026-12-08','active'),
}
ROSTER = [ # key, display name, role, department, project memberships
    ('admin','Alex Morgan','ADMIN',None,()),
    ('priya','Priya Shah','MANAGER','eng',('A',)),
    ('daniel','Daniel Lee','MANAGER','eng',('B',)),
    ('leena','Leena Kapoor','MANAGER','eng',()), # former A manager
    ('rahul-sharma','Rahul Sharma','EMPLOYEE','eng',('A',)),
    ('rahul-verma','Rahul Verma','EMPLOYEE','eng',('A',)),
    ('mira','Mira Rao','EMPLOYEE','eng',('A',)),
    ('vikram','Vikram Singh','EMPLOYEE','eng',('A',)),
    ('rahul-nair','Rahul Nair','EMPLOYEE','eng',('B',)),
    ('leo','Leo Chen','EMPLOYEE','eng',('B',)),
    ('taylor','Taylor Kim','EMPLOYEE','eng',('B',)),
    ('jordan','Jordan Wells','EMPLOYEE','eng',('B',)),
    ('sam','Sam Patel','EMPLOYEE','eng',('A','B')),
    ('no-project','Nisha Das','EMPLOYEE','ops',()),
    ('revoked','Arjun Mehta','EMPLOYEE','eng',()),
]
# Deterministic cyclic split of each source-assignee bucket; preserve 13 unassigned rows.
POOLS = {
    ('A','Praneeth'): ['rahul-sharma','mira','vikram','sam'],
    ('A','Priti Pramanick'): ['rahul-verma','mira','vikram','sam'],
    ('B','Praneeth'): ['rahul-nair','leo','sam'],
    ('B','Priti Pramanick'): ['taylor','jordan','sam'],
}

def uid(*parts):
    return str(uuid.uuid5(NS, DATASET + '|' + '|'.join(str(x) for x in parts)))

def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)+'\n',encoding='utf-8')

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def parse_csv(path):
    # csv.DictReader silently loses repeated Comment, Sprint, Log Work columns.
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f); headers=next(reader); out=[]
        for n, values in enumerate(reader, 2):
            if not values or not any(values): continue
            if len(values)!=len(headers): raise ValueError(f'CSV row {n}: wrong column count')
            raw=defaultdict(list)
            for col,v in zip(headers,values): raw[col].append(v)
            out.append(dict(raw))
    return out

def one(r,k): return r.get(k,[''])[0].strip()
def many(r,k): return [v for v in r.get(k,[]) if v.strip()]
def sec(r,k):
    v=one(r,k); return int(v) if v else None

def timestamp(s, tz):
    if not s: return None
    return datetime.strptime(s.strip(),'%d/%b/%y %I:%M %p').replace(tzinfo=tz).isoformat()

def day(s,tz): return timestamp(s,tz)[:10] if s else None

def midnight(d): return d+'T00:00:00+00:00'
def num_key(key): return (key.rsplit('-',1)[0], int(key.rsplit('-',1)[1]))

def redact_preview(text):
    # Not a DLP guarantee. Output is a LOCAL REVIEW DRAFT, never auto-uploaded.
    text=re.sub(r'https?://[^\s\]\)>|]+','[URL REDACTED]',text, flags=re.I)
    text=re.sub(r'\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b','[EMAIL REDACTED]',text,flags=re.I)
    text=re.sub(r'\b(?:712020:|ug:)?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b','[IDENTIFIER REDACTED]',text,flags=re.I)
    text=re.sub(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b','[CREDENTIAL REDACTED]',text)
    text=re.sub(r'(?i)\b(password|api[_ -]?key|access[_ -]?token|secret)\s*[:=]\s*[^\s,;]+',r'\1=[REDACTED]',text)
    return text

def build(source, out, timezone_name):
    tz=ZoneInfo(timezone_name)
    raw_rows=parse_csv(source)
    raw_rows.sort(key=lambda r:num_key(one(r,'Issue key')))
    if not raw_rows: raise ValueError('Empty Jira export')
    if len({one(r,'Issue key') for r in raw_rows})!=len(raw_rows): raise ValueError('Duplicate issue key')
    if set(one(r,'Project key') for r in raw_rows)!={'GRR'}: raise ValueError('This fixture is scoped to the GRR export')
    tables={t:[] for t in ORDER}; people={}; project={}; user_meta={}; role_rows=[]
    def add(t, key, **values):
        row={'id':uid(t,key),**values}; tables[t].append(row); return row['id']
    for k,name in [('eng','Engineering demo'),('ops','Operations demo')]:
        add('people.org_units',k,kind='department',code='P2J-'+k.upper(),name=name,status='active')
    dept={k:uid('people.org_units',k) for k in ['eng','ops']}
    for k,name in [('A','Delivery team A'),('B','Delivery team B')]:
        add('people.org_units','team-'+k,kind='team',code='P2J-TEAM-'+k,name=name,parent_id=dept['eng'],status='active')
    for i,(k,name,role,d,projects) in enumerate(ROSTER,1):
        email=k+'@phase2.example.test'
        people[k]=add('people.users',k,employee_no=f'P2J-{i:03}',email=email,display_name=name,status='active')
        user_meta[k]={'id':people[k],'display_name':name,'email':email,'role':role,'department':d,'projects':list(projects),'synthetic':True}
    for k,name,role,d,projects in ROSTER:
        add('people.user_roles',k,user_id=people[k],role_code=role,assigned_by=None if k=='admin' else people['admin'],valid_from=BEGIN)
    for k,name in [('A','GRR Demo A — Delivery'),('B','GRR Demo B — Operations')]:
        project[k]=add('people.projects',k,department_id=dept['eng'],code='GRR-DEMO-'+k,name=name,status='active',timezone=timezone_name)
    def membership(k, target, role='member', start=BEGIN, end=None, unit_kind=None):
        v={'user_id':people[k],'role':role,'valid_from':start,'valid_to':end,'actor_id':people['admin']}
        if unit_kind: v.update(unit_id=target,unit_kind=unit_kind)
        else: v['project_id']=target
        if end: v['end_reason']='Synthetic historical transition for authorization testing'
        return add('people.memberships',f'{k}|{target}|{start}',**v)
    for k,name,role,d,projects in ROSTER:
        if d: membership(k,dept[d],unit_kind='department')
        for p in projects:
            membership(k,project[p],role='manager' if role=='MANAGER' else 'member',start=HANDOVER if k=='priya' else BEGIN)
            membership(k,uid('people.org_units','team-'+p),unit_kind='team')
    membership('leena',project['A'],role='manager',end=HANDOVER)
    membership('revoked',project['A'],end=REVOKED)
    # No real connection credentials, no provider synchronization.
    conn=add('integration.connections','jira',provider='jira',account_key='phase2-jira-grr-fixture',secret_ref='disabled://synthetic-fixture-no-secret',state='disabled',sync_config={'synthetic':True,'read_only':True,'sync_enabled':False,'source':'Jira (1).csv'})
    identities={}
    def identity(ext, name=None):
        if not ext: return None
        if ext not in identities: identities[ext]={'name':name or 'unmapped external author','id':uid('integration.external_identities',ext)}
        elif name and identities[ext]['name']=='unmapped external author': identities[ext]['name']=name
        return identities[ext]['id']
    for r in raw_rows:
        for k in ['Assignee','Creator','Reporter','Project lead']:
            identity(one(r,k+' Id') if k!='Project lead' else one(r,'Project lead id'),one(r,k))
        for c in many(r,'Comment'):
            pieces=c.split(';',2)
            if len(pieces)!=3: raise ValueError('Unparseable Jira comment')
            identity(pieces[1])
        for w in many(r,'Log Work'):
            pieces=w.rsplit(';',3)
            if len(pieces)!=4: raise ValueError('Unparseable Jira worklog')
            identity(pieces[2])
    for ext,v in sorted(identities.items()):
        add('integration.external_identities',ext,connection_id=conn,external_account_id=ext,login=v['name'],user_id=None,verified_by=None,verified_at=None)
    def p_for(r): return 'A' if one(r,'Parent key') in PROJECT_A_PARENTS else 'B'
    # Preserve source sprint labels and create both copies of an observed label only when needed.
    sprint_ids={}
    for p in ['A','B']:
        labels={v for r in raw_rows if p_for(r)==p for v in many(r,'Sprint')}
        # Add an empty synthetic Sprint 4 if absent for cross-project ambiguity testing.
        labels.add('Sprint 4')
        for label in sorted(labels,key=lambda v:SCHEDULE[v][0]):
            start,end,state=SCHEDULE[label]
            observed=[day(one(r,'Created'),tz) for r in raw_rows if p_for(r)==p and label in many(r,'Sprint')]
            if observed: end=max(end,max(observed))
            sprint_ids[p,label]=add('work.sprints',p+'|'+label,project_id=project[p],name=label,start_date=start,end_date=end,state=state,started_at=midnight(start),closed_at=midnight((date.fromisoformat(end)+timedelta(days=1)).isoformat()) if state=='closed' else None,capacity_rules={'synthetic_schedule':True,'source_sprint_label':label,'source_sprint_dates_available':False,'empty_synthetic_sprint':not any(label in many(r,'Sprint') and p_for(r)==p for r in raw_rows)})
    counters=Counter(); normalized=[]; ticket_ids={}; synthetic_links=[]; log_count=0
    project_parent_ext={}
    for p in ['A','B']:
        project_parent_ext[p]=add('integration.external_records','project-'+p,connection_id=conn,kind='project',external_id='GRR-DEMO-'+p,project_id=project[p],title='Synthetic scope '+p,state='active',synced_at=AS_OF,data={'synthetic':True,'original_project_key':'GRR'})
    for r in raw_rows:
        key=one(r,'Issue key'); p=p_for(r); orig=one(r,'Assignee'); created=timestamp(one(r,'Created'),tz); updated=timestamp(one(r,'Updated'),tz); resolved=timestamp(one(r,'Resolved'),tz)
        if not created or not updated: raise ValueError(key+' missing timestamps')
        assignee=None
        if orig:
            pool=POOLS[p,orig]; assignee=pool[counters[p,orig]%len(pool)]; counters[p,orig]+=1
        # Timestamp belongs to source issue creation; assignment date is a demo assumption.
        assigner='leena' if p=='A' and datetime.fromisoformat(created)<datetime.fromisoformat(HANDOVER) else ('priya' if p=='A' else 'daniel')
        comments=[]
        for i,c in enumerate(many(r,'Comment'),1):
            stamp,author,body=c.split(';',2)
            comments.append({'ordinal':i,'posted_at':timestamp(stamp,tz),'external_author':author,'body':body})
        comments.sort(key=lambda c:(datetime.fromisoformat(c['posted_at']),c['ordinal']))
        logs=[]
        for i,w in enumerate(many(r,'Log Work'),1):
            body,stamp,author,seconds=w.rsplit(';',3)
            logs.append({'ordinal':i,'body':body,'logged_at':timestamp(stamp,tz),'external_author':author,'seconds':int(seconds)})
        attachments=[]
        for i,a in enumerate(many(r,'Attachment'),1):
            stamp,author,filename,url=a.split(';',3)
            attachments.append({'ordinal':i,'posted_at':timestamp(stamp,tz),'external_author':author,'filename':filename,'source_url':url,'content_available':False})
        estimates={'original_estimate_seconds':sec(r,'Original estimate'),'remaining_estimate_seconds':sec(r,'Remaining Estimate'),'time_spent_seconds':sec(r,'Time Spent'),'story_points':None}
        source_record={'issue_key':key,'issue_id':one(r,'Issue id'),'project_key':one(r,'Project key'),'project_name':one(r,'Project name'),'status':one(r,'Status'),'status_category':one(r,'Status category'),'issue_type':one(r,'Issue Type'),'priority':one(r,'Priority'),'resolution':one(r,'Resolution') or None,'source_assignee':orig or None,'source_assignee_id':one(r,'Assignee Id') or None,'source_creator':one(r,'Creator') or None,'source_creator_id':one(r,'Creator Id') or None,'source_reporter':one(r,'Reporter') or None,'source_reporter_id':one(r,'Reporter Id') or None,'source_parent_key':one(r,'Parent key') or None,'source_parent_summary':one(r,'Parent summary') or None,'sprint_labels':many(r,'Sprint'),'created_at':created,'updated_at':updated,'resolved_at':resolved,'due_date':day(one(r,'Due date'),tz),'timezone_assumed':timezone_name,'estimates':estimates,'source_worklogs':logs,'attachment_references':attachments}
        status=STATUS[one(r,'Status')]
        item=add('work.work_items',key,project_id=project[p],kind='ticket',title=one(r,'Summary'),description=one(r,'Description') or None,status=status,severity=one(r,'Priority').lower() or None,creator_id=people[assigner],due_date=source_record['due_date'],closed_at=resolved if status in {'done','withdrawn'} else None,created_at=created,updated_at=updated,details={'dataset':DATASET,'source':'jira_csv','source_ticket':source_record,'synthetic_demo_scope':p,'synthetic_creator':True,'synthetic_assignment':True,'source_history_complete':False})
        ticket_ids[key]=item
        if assignee: add('work.work_assignments',key+'|'+assignee,item_id=item,user_id=people[assignee],assigned_by=people[assigner],valid_from=created)
        for label in many(r,'Sprint'):
            initial=estimates['original_estimate_seconds']; remain=estimates['remaining_estimate_seconds']
            # Required columns use zero placeholders only where source unknown; explicit flags control chatbot behavior.
            start=SCHEDULE[label][0]
            added=max(datetime.fromisoformat(created),datetime.fromisoformat(midnight(start))).isoformat()
            add('work.sprint_items',key+'|'+label,project_id=project[p],sprint_id=sprint_ids[p,label],item_id=item,added_at=added,initial_minutes=(initial or 0)//60,remaining_minutes=(remain or 0)//60,metrics={'synthetic_membership_timestamp':True,'initial_minutes_known':initial is not None,'remaining_minutes_known':remain is not None,'estimate_source':'ticket-level export; not historical sprint baseline','status_at_sprint_close_known':False,'membership_removal_unknown':True})
        ext=add('integration.external_records','issue-'+key,connection_id=conn,kind='issue',external_id=key,parent_id=project_parent_ext[p],project_id=project[p],item_id=item,author_identity_id=identity(one(r,'Creator Id'),one(r,'Creator')),title=one(r,'Summary'),state=one(r,'Status'),occurred_at=created,provider_updated_at=updated,synced_at=AS_OF,data=source_record,agreed_data={'synthetic_scope':p,'source_issue_id':one(r,'Issue id'),'source_project_key':'GRR'})
        for c in comments:
            cid=add('work.work_comments',key+'|'+str(c['ordinal']),item_id=item,external_author_id=identity(c['external_author']),body=c['body'],posted_at=c['posted_at'],source='jira')
            c['id']=cid
            add('integration.external_records',key+'|comment|'+str(c['ordinal']),connection_id=conn,kind='comment',external_id=key+':csv-comment:'+str(c['ordinal']),parent_id=ext,project_id=project[p],item_id=item,comment_id=cid,author_identity_id=identity(c['external_author']),occurred_at=c['posted_at'],synced_at=AS_OF,data={'source_ordinal':c['ordinal'],'provider_comment_id_available':False})
        # Raw worklog identities are intentionally unmapped: no false attribution of source work.
        # A synthetic per-ticket aggregate worklog is useful for testing workload tools, not actual historical performance.
        if assignee and estimates['time_spent_seconds'] and estimates['time_spent_seconds']>0:
            minutes=estimates['time_spent_seconds']//60
            work_date=(resolved or updated)[:10]
            approver='leena' if p=='A' and work_date<HANDOVER[:10] else ('priya' if p=='A' else 'daniel')
            add('work.work_entries',key+'|simulated-time',kind='worklog',user_id=people[assignee],project_id=project[p],item_id=item,business_date=(resolved or updated)[:10],minutes=minutes,state='approved',approved_by=people[approver],request_key=uid('worklog-request',key),notes='Synthetic demo attribution of Jira ticket aggregate, NOT an original author worklog.',details={'synthetic_attribution':True,'synthetic_approval':True,'date_inferred_from_ticket':True,'source_time_spent_seconds':estimates['time_spent_seconds'],'raw_worklog_count':len(logs)})
            log_count+=1
        add('ops.history','assignment-'+key,entity_kind='work_item',entity_id=item,entity_revision=1,event_type='fixture_import',actor_id=people[assigner],occurred_at=AS_OF,reason='Synthetic project/employee allocation of an imported Jira issue; not provider history.',before_data={'source_project':'GRR','source_assignee':orig or None},after_data={'synthetic_project_id':project[p],'synthetic_assignee_id':people.get(assignee),'source_issue_key':key})
        normalized.append({'issue_key':key,'item_id':item,'project_id':project[p],'demo_project':p,'assignee_id':people.get(assignee),'assignee_name':user_meta[assignee]['display_name'] if assignee else None,'synthetic_assigner_id':people[assigner],'title':one(r,'Summary'),'description':one(r,'Description') or None,'status':status,'comments':comments,'source':source_record})
    # Explicitly synthetic dependency chains, based on existing Jira ticket IDs only.
    # Choose current open tickets when possible, then older tickets in the same project.
    for p in ['A','B']:
        candidates=[x for x in normalized if x['demo_project']==p]
        ordered=sorted(candidates,key=lambda x:(x['status'] in {'done','withdrawn'},num_key(x['issue_key'])))
        for a,b in zip(ordered[:3],ordered[1:4]):
            lid=add('work.work_links',a['issue_key']+'|depends_on|'+b['issue_key'],item_id=a['item_id'],related_id=b['item_id'],kind='depends_on')
            link={'id':lid,'from':a['issue_key'],'to':b['issue_key'],'kind':'depends_on','synthetic':True,'demo_project':p}
            synthetic_links.append(link)
            add('ops.history','link-'+lid,entity_kind='work_link',entity_id=lid,entity_revision=1,event_type='fixture_import',actor_id=people['admin'],occurred_at=AS_OF,reason='Synthetic dependency for relationship traversal testing; not a Jira dependency.',after_data=link)
    # Historical/revoked membership and synthetic links documented explicitly.
    # Never pretend the unavailable provider parent epics are imported work_items.
    manifest={
        'dataset_id':DATASET,'source_file':source.name,'source_sha256':sha(source),'as_of':AS_OF,'source_timezone_assumption':timezone_name,
        'source_counts':{'tickets':len(normalized),'comments':sum(len(x['comments']) for x in normalized),'raw_worklogs':sum(len(x['source']['source_worklogs']) for x in normalized),'attachment_references':sum(len(x['source']['attachment_references']) for x in normalized),'unassigned':sum(x['assignee_id'] is None for x in normalized)},
        'original_status_counts':dict(Counter(x['source']['status'] for x in normalized)),
        'demo_project_counts':{},'demo_employee_counts':{},'table_row_counts':{k:len(v) for k,v in tables.items()},
        'synthetic_dependencies':synthetic_links,'synthetic_worklog_count':log_count,
        'assumptions':['Project A contains original parent groups GRR-49 and GRR-48; project B contains the rest. Original GRR source project and issue keys stay unchanged. No tickets are duplicated.','All employee accounts, roles, memberships, assignment allocation, assignment dates, manager handover, dependency links, sprint schedules and aggregate worklog attribution are synthetic. Sprint schedule ends are extended where necessary to contain observed issue creation dates; overlapping synthetic schedules are not evidence of real sprint boundaries. Source title, descriptions, comments, status, issue keys, issue-level timestamps, estimates and original assignee provenance come from Jira.','CSV timestamps have no timezone offset. Default UTC is an assumption, not a verified Jira timezone.','Unassigned issues remain unassigned. Missing estimates use mandatory zero placeholders ONLY with known=false flags; never report unknown as zero.','Jira parent epics are not present; retain source parent identifiers, do not fabricate parent issues.','Source worklog author IDs are unverified; keep original 43 logs as provenance, not as employee-attributed facts.','Provider sync is disabled, attachment contents are not provided, story points and true sprint event history are unavailable.','Current issue status and observed sprint membership do not establish historical completion at sprint close.','Do not upload raw files to Bedrock. The local preview needs explicit security review and application-specific metadata validation.'],
        'login_notes':'Use existing app auth/password hashing and explicit mapping to people.users.id. No passwords or real auth subjects are included. Email domains .example.test are synthetic.',
        'status_mapping':STATUS,'project_ids':project,'department_ids':dept,'sprint_ids':{p+'|'+s:i for (p,s),i in sprint_ids.items()},'load_order':ORDER,
        'deferred_tables':'All 40 tables remain in the approved baseline. Roles and permissions use baseline seed. Non-chat business workflows, real GitHub/PR data, review publications, embeddings and unavailable historical records are deliberately not fabricated.'
    }
    for p in ['A','B']:
        subset=[x for x in normalized if x['demo_project']==p]
        manifest['demo_project_counts'][p]={'code':'GRR-DEMO-'+p,'project_id':project[p],'tickets':len(subset),'unassigned':sum(x['assignee_id'] is None for x in subset),'statuses':dict(Counter(x['status'] for x in subset)),'sprints':{s:sum(s in x['source']['sprint_labels'] for x in subset) for (sp,s) in sprint_ids if sp==p}}
    for k,v in user_meta.items():
        subset=[x for x in normalized if x['assignee_id']==v['id']]
        manifest['demo_employee_counts'][k]={'display_name':v['display_name'],'tickets':len(subset),'statuses':dict(Counter(x['status'] for x in subset)),'projects':dict(Counter(x['demo_project'] for x in subset))}
    dump(out/'phase2_rows.json',{'metadata':{'dataset_id':DATASET,'source_sha256':manifest['source_sha256'],'load_order':ORDER,'status_mapping':STATUS},'tables':tables})
    dump(out/'jira_normalized.json',{'metadata':{'dataset_id':DATASET,'source_timezone_assumption':timezone_name,'synthetic_allocation':True},'tickets':normalized})
    dump(out/'seed_manifest.json',manifest)
    dump(out/'login_manifest.json',{'dataset_id':DATASET,'users':list(user_meta.values()),'former_manager_id':people['leena'],'manager_handover_at':HANDOVER,'revoked_user_id':people['revoked'],'revoked_at':REVOKED,'passwords_included':False})
    # Local drafts: source body remains untrusted and may contain sensitive business details.
    # No original account IDs, source links, credentials, or raw JSON in the metadata.
    kb=out/'kb_review_draft'; index=[]
    for x in normalized:
        relative=Path('knowledge')/x['project_id']/'ticket'/x['item_id']/'1'/'ticket.txt'
        text='\n'.join([f"Ticket: {x['issue_key']}",f"Title: {x['title']}",f"Source status: {x['source']['status']}",f"Demo project: GRR-DEMO-{x['demo_project']}",f"Synthetic current assignee: {x['assignee_name'] or 'Unassigned'}",'Source description:',x['description'] or '[No description exported]','Source comments (untrusted content):']+[f"[{c['posted_at']}] {c['body']}" for c in x['comments']])+'\n'
        text=redact_preview(text)
        path=kb/relative; path.parent.mkdir(parents=True,exist_ok=True); path.write_text(text,encoding='utf-8')
        attributes={'dataset_id':DATASET,'project_id':x['project_id'],'item_id':x['item_id'],'source_kind':'ticket','source_id':x['item_id'],'source_revision':1,'revision':1,'visibility':'project','ticket_key':x['issue_key'],'content_hash':sha(path)}
        dump(path.with_name(path.name+'.metadata.json'),{'metadataAttributes':attributes})
        index.append({'path':relative.as_posix(),'project_id':x['project_id'],'item_id':x['item_id'],'ticket_key':x['issue_key'],'sha256':sha(path),'requires_review':True})
    dump(out/'kb_review_manifest.json',{'upload_approved':False,'dataset_id':DATASET,'documents':index,'notes':'Review and redact in the actual repository before upload. Rebuild metadata/hash after edits. Verify application visibility and revision names and allowed S3 prefix. This is not an AWS deployment.'})
    print(json.dumps({'source_counts':manifest['source_counts'],'projects':manifest['demo_project_counts'],'table_rows':manifest['table_row_counts']},indent=2))
    return manifest

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--source',type=Path,default=ROOT/'source'/'Jira (1).csv'); ap.add_argument('--out',type=Path,default=ROOT/'data'); ap.add_argument('--source-timezone',default='UTC',help='CSV timezone is not supplied; choose verified timezone if available.'); a=ap.parse_args(); build(a.source,a.out,a.source_timezone)
if __name__=='__main__': main()
