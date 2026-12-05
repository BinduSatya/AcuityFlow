#!/usr/bin/env python3
"""Load Phase 2 rows into an existing approved PostgreSQL baseline; dry run by default.
Requires psycopg 3. No DDL, deletes, truncates, credential creation or AWS calls.
Use only an isolated fixture/staging database, never the live POC database.
"""
from __future__ import annotations
import argparse, json, os, sys
from pathlib import Path
from build_seed import ORDER, ROOT


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rows',type=Path,default=ROOT/'data'/'phase2_rows.json')
    p.add_argument('--confirm-db-name',required=True,help='Exact current_database() of isolated target, even for rollback test.')
    p.add_argument('--apply',action='store_true',help='Commit fixture rows instead of rolling back.')
    a=p.parse_args()
    dsn=os.environ.get('PHASE2_SEED_DSN')
    if not dsn: p.error('Set PHASE2_SEED_DSN using existing secret/config handling. Never commit it.')
    try:
        import psycopg
        from psycopg import sql
        from psycopg.types.json import Jsonb
    except ImportError: p.error('Install psycopg[binary] in your existing environment if not already installed.')
    payload=json.loads(a.rows.read_text(encoding='utf-8'))
    if payload['metadata']['load_order'] != ORDER or set(payload['tables'])!=set(ORDER): p.error('Unexpected table list or load order')
    db=psycopg.connect(dsn,connect_timeout=10)
    counts={}
    try:
        with db.cursor() as cur:
            cur.execute('SELECT current_database()')
            actual=cur.fetchone()[0]
            if actual!=a.confirm_db_name: raise ValueError('Target database does not match --confirm-db-name')
            if actual.lower() in {'postgres','template0','template1','sprintpulse_demo'}:
                raise ValueError('Refusing standard or legacy POC database; use an isolated Phase 2 database')
            cur.execute("SET LOCAL lock_timeout='5s'")
            cur.execute("SET LOCAL statement_timeout='120s'")
            cur.execute('SET CONSTRAINTS ALL DEFERRED')
            cur.execute('SELECT code,id FROM people.roles WHERE is_active')
            roles=dict(cur.fetchall())
            for role in ('ADMIN','MANAGER','EMPLOYEE'):
                if role not in roles: raise ValueError('Missing active baseline role '+role)
            for table in ORDER:
                schema,name=table.split('.')
                cur.execute('SELECT column_name, data_type, udt_name, is_generated FROM information_schema.columns WHERE table_schema=%s AND table_name=%s',(schema,name))
                cols={r[0]:r[1:] for r in cur.fetchall()}
                if not cols: raise ValueError('Missing baseline table '+table)
                inserted=0; existing=0
                for source in payload['tables'][table]:
                    row=dict(source)
                    if table=='people.user_roles': row['role_id']=roles[row.pop('role_code')]
                    # Validate against actual baseline; no silent skipping unknown columns.
                    for col in row:
                        if col not in cols or cols[col][2]!='NEVER': raise ValueError(f'Column missing or generated: {table}.{col}')
                    columns=list(row)
                    def adapt(k):
                        v=row[k]
                        return Jsonb(v) if cols[k][0] in ('json','jsonb') and v is not None else v
                    values=[adapt(k) for k in columns]
                    target=sql.Identifier(schema,name)
                    stmt=sql.SQL('INSERT INTO {} ({}) VALUES ({}) ON CONFLICT (id) DO NOTHING RETURNING id').format(target,sql.SQL(',').join(map(sql.Identifier,columns)),sql.SQL(',').join(sql.Placeholder() for _ in columns))
                    cur.execute(stmt,values)
                    if cur.fetchone(): inserted+=1
                    else:
                        # Re-run safe: never update existing rows. Mismatched deterministic IDs abort transaction.
                        # Type inference from column operator context preserves UUID/date/timestamptz/JSON comparison.
                        checks=sql.SQL(' AND ').join(sql.SQL('{} IS NOT DISTINCT FROM {}').format(sql.Identifier(k),sql.Placeholder()) for k in columns)
                        cur.execute(sql.SQL('SELECT 1 FROM {} WHERE id=%s AND {}').format(target,checks),(row['id'],*values))
                        if not cur.fetchone(): raise ValueError(f'Fixture ID conflict with different data: {table} {row["id"]}')
                        existing+=1
                counts[table]={'inserted':inserted,'already_matching':existing}
            # Force deferred constraints to execute before dry-run rollback.
            cur.execute('SET CONSTRAINTS ALL IMMEDIATE')
        if a.apply: db.commit()
        else: db.rollback()
        print(json.dumps({'database':actual,'committed':a.apply,'tables':counts},indent=2))
    except Exception:
        db.rollback()
        print('Import failed; transaction rolled back. Inspect schema, role/status vocabulary or conflicting fixture IDs; do not bypass constraints.',file=sys.stderr)
        raise
    finally: db.close()

if __name__=='__main__': main()
