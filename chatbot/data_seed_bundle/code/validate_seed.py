#!/usr/bin/env python3
"""Offline fixture checks against original Jira CSV, relational references and KB draft hashes."""
from __future__ import annotations
import json, hashlib, uuid
from collections import Counter
from pathlib import Path
from build_seed import ROOT, ORDER, STATUS, parse_csv, one, many

def read(name): return json.loads((ROOT/'data'/name).read_text(encoding='utf-8'))
def check(x,msg):
    if not x: raise AssertionError(msg)

def main():
    source=ROOT/'source'/'Jira (1).csv'; raw=parse_csv(source)
    m=read('seed_manifest.json'); t=read('phase2_rows.json')['tables']; n=read('jira_normalized.json')['tickets']; l=read('login_manifest.json'); kb=read('kb_review_manifest.json')
    ids={k:{r['id']:r for r in rows} for k,rows in t.items()}
    check(set(t)==set(ORDER),'table set'); check(len(raw)==len(n)==89,'exact ticket count')
    check(hashlib.sha256(source.read_bytes()).hexdigest()==m['source_sha256'],'source hash')
    check(len({x['issue_key'] for x in n})==len(n),'unique Jira keys')
    check(set(x['issue_key'] for x in n)=={one(r,'Issue key') for r in raw},'all source issue keys')
    bykey={one(r,'Issue key'):r for r in raw}; items=ids['work.work_items']; people=ids['people.users']; projects=ids['people.projects']; sprints=ids['work.sprints']; external=ids['integration.external_records']; comments=ids['work.work_comments']; identities=ids['integration.external_identities']; units=ids['people.org_units']; memberships=t['people.memberships']; conn=ids['integration.connections']
    for name,rows in t.items():
        check(len(ids[name])==len(rows),name+' duplicate id'); check(m['table_row_counts'][name]==len(rows),name+' count')
        for r in rows: uuid.UUID(r['id'])
    for r in n:
        orig=bykey[r['issue_key']]; item=items[r['item_id']]
        check(r['title']==one(orig,'Summary') and r['description']==(one(orig,'Description') or None),'title/description changed')
        check(r['source']['status']==one(orig,'Status') and r['status']==STATUS[one(orig,'Status')],'source status changed')
        check(r['source']['source_assignee']==(one(orig,'Assignee') or None),'source assignee lost')
        check(r['source']['sprint_labels']==many(orig,'Sprint'),'source sprint lost')
        check(Counter(c['body'] for c in r['comments'])==Counter(c.split(';',2)[2] for c in many(orig,'Comment')),'comment content lost')
        check(len(r['source']['source_worklogs'])==len(many(orig,'Log Work')),'worklog lost')
        check(len(r['source']['attachment_references'])==len(many(orig,'Attachment')),'attachment reference lost')
        check(item['project_id']==r['project_id'] and item['project_id'] in projects,'item project')
        assigned=[a for a in t['work.work_assignments'] if a['item_id']==item['id']]
        check(len(assigned)==(1 if r['assignee_id'] else 0),'assignment count')
        if assigned: check(assigned[0]['user_id']==r['assignee_id'] and assigned[0]['user_id'] in people,'assignment target')
        check(bool(r['assignee_id'])==bool(one(orig,'Assignee')),'unassigned status altered')
        for c in r['comments']: check(comments[c['id']]['item_id']==item['id'] and comments[c['id']]['body']==c['body'],'comment reference')
    for p in projects.values(): check(p['department_id'] in units,'project department')
    for r in memberships:
        check(r['user_id'] in people and r['actor_id'] in people,'membership users')
        check(bool(r.get('unit_id')) != bool(r.get('project_id')),'membership scope')
        check(not r.get('unit_id') or units[r['unit_id']]['kind']==r['unit_kind'],'unit kind')
        check(not r.get('project_id') or r['project_id'] in projects,'membership project')
        if r['role']=='manager': check(any(a['user_id']==r['user_id'] and a['role_code']=='MANAGER' for a in t['people.user_roles']),'manager role')
    for p in projects:
        active=[r for r in memberships if r.get('project_id')==p and r['role']=='manager' and r['valid_to'] is None]
        check(len(active)==1,'one current manager per project')
        check(sum(r['state']=='active' and r['project_id']==p for r in sprints.values())<=1,'multiple active sprints')
    for a in t['work.work_assignments']:
        check(a['assigned_by'] in people,'assignment actor')
        check(any(r.get('project_id')==items[a['item_id']]['project_id'] and r['user_id']==a['user_id'] and r['valid_from']<=a['valid_from'] and (r['valid_to'] is None or a['valid_from']<r['valid_to']) for r in memberships),'assignment lacks membership')
    for r in t['work.sprint_items']:
        sp=sprints[r['sprint_id']]; check(sp['project_id']==items[r['item_id']]['project_id']==r['project_id'],'cross-project sprint'); check(sp['start_date']<=r['added_at'][:10]<=sp['end_date'],'synthetic membership outside dates'); check(r['initial_minutes']>=0 and r['remaining_minutes']>=0,'negative estimate')
    for r in comments.values(): check(r['item_id'] in items and r['external_author_id'] in identities,'comment FK')
    for r in t['work.work_links']: check(r['item_id']!=r['related_id'] and items[r['item_id']]['project_id']==items[r['related_id']]['project_id'],'cross-project or self dependency')
    for r in t['work.work_entries']:
        check(r['project_id']==items[r['item_id']]['project_id'] and r['user_id'] in people and r['approved_by'] in people and r['approved_by']!=r['user_id'],'worklog FK/approval')
        check(r['minutes']>=0 and r['details']['synthetic_attribution'],'worklog provenance')
    for r in external.values():
        check(r['connection_id'] in conn,'external connection')
        if r.get('parent_id'): check(r['parent_id'] in external and external[r['parent_id']]['project_id']==r['project_id'],'external parent')
        if r.get('item_id'): check(items[r['item_id']]['project_id']==r['project_id'],'external item project')
        if r.get('comment_id'): check(comments[r['comment_id']]['item_id']==r['item_id'],'external comment')
        if r.get('author_identity_id'): check(r['author_identity_id'] in identities,'external author')
    check(len(l['users'])==len(people)==15 and all('password' not in u for u in l['users']),'login manifest')
    check(not kb['upload_approved'] and len(kb['documents'])==89,'KB review gate')
    for d in kb['documents']:
        f=ROOT/'data'/'kb_review_draft'/d['path']; md=json.loads(f.with_name(f.name+'.metadata.json').read_text())['metadataAttributes']
        check(hashlib.sha256(f.read_bytes()).hexdigest()==d['sha256']==md['content_hash'],'KB content hash')
        check(md['project_id']==items[d['item_id']]['project_id'] and md['item_id']==d['item_id'] and md['dataset_id']==m['dataset_id'],'KB canonical scope')
    counts={'tickets':len(n),'comments':sum(len(x['comments']) for x in n),'raw_worklogs':sum(len(x['source']['source_worklogs']) for x in n),'attachment_references':sum(len(x['source']['attachment_references']) for x in n),'unassigned':sum(x['assignee_id'] is None for x in n)}
    check(counts==m['source_counts'],'source aggregate counts')
    result={'offline_validation':'PASS','source_counts':counts,'insert_payload_rows':sum(map(len,t.values())),'populated_tables':len(t),'kb_review_drafts':len(kb['documents']),'postgres_import_executed':False,'aws_operations_executed':False}
    print(json.dumps(result,indent=2))
if __name__=='__main__': main()
