"""Start or reuse a private loopback-only server with synthetic credentials."""
import argparse, json, os, secrets, sqlite3, stat, sys
from datetime import datetime,timedelta,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from server.core import bootstrap,create_app
parser=argparse.ArgumentParser()
parser.add_argument('directory',help='private fixture directory outside the repository')
parser.add_argument('--reuse-existing',action='store_true',help='reuse the existing synthetic database without reseeding it')
parser.add_argument('--enable-practice-logins',action='store_true',help='enable aliases loaded from the private fixture directory')
args=parser.parse_args()
p=Path(args.directory).resolve(); db_path=p/'test.sqlite3'; credential_path=p/'credentials.json'
if not p.is_dir(): raise SystemExit('Fixture directory must already exist')
if args.reuse_existing:
 if not db_path.is_file() or not credential_path.is_file(): raise SystemExit('Reuse requires the existing fixture database and credentials.json')
 pw=json.loads(credential_path.read_text())
 if not isinstance(pw,dict): raise SystemExit('Invalid fixture credentials file')
else:
 if any(p.iterdir()): raise SystemExit('Use a new empty private directory; existing fixture data will not be overwritten')
 pw={x:secrets.token_urlsafe(18) for x in ['admin','manager','staff','eho','reviewer']}
aliases={}
if args.enable_practice_logins:
 alias_path=p/'practice-login-aliases.json'
 if not args.reuse_existing or not alias_path.is_file(): raise SystemExit('Practice aliases require reuse mode and a private alias file')
 if stat.S_IMODE(alias_path.stat().st_mode)&0o077: raise SystemExit('Practice alias file must be accessible only to its owner')
 aliases=json.loads(alias_path.read_text())
 if not isinstance(aliases,dict) or set(aliases)!={'staff','manager'}: raise SystemExit('Practice alias file must define only staff and manager')
 for name in ('staff','manager'):
  value=aliases[name]
  if not isinstance(value,dict) or set(value)!={'email','password'} or not isinstance(value['email'],str) or not value['email'].lower().endswith('@example.test') or not isinstance(value['password'],str) or not 0<len(value['password'])<=256:
   raise SystemExit(f'Invalid synthetic {name} alias configuration')
app_config={'TESTING':True,'DATABASE':str(db_path),'PRACTICE_FIXTURE_MODE':bool(args.enable_practice_logins),'PRACTICE_LOGIN_ALIASES':aliases}
app=create_app(app_config)
if not args.reuse_existing:
 con=sqlite3.connect(str(db_path),isolation_level=None);bootstrap(con,'admin@example.test','Synthetic admin',pw['admin']);con.close()
if not args.reuse_existing:
 c=app.test_client();tok=c.post('/api/login',json={'email':'admin@example.test','password':pw['admin']}).json['token']; hdr={'Authorization':'Bearer '+tok}
 for role,areas in [('manager',['deli','bistro-foh']),('staff',['deli']),('eho',['deli']),('reviewer',['deli'])]:
  if args.enable_practice_logins and role=='staff':
   d={'email':aliases['staff']['email'],'display_name':'Daniel','password':pw['staff'],'role':'admin','areas':[]}
  elif args.enable_practice_logins and role=='manager':
   d={'email':aliases['manager']['email'],'display_name':'Marlon','password':pw['manager'],'role':'manager','areas':areas}
  else:
   d={'email':role+'@example.test','display_name':'Synthetic '+role,'password':pw[role],'role':role,'areas':areas}
  if role=='reviewer': d['role']='manager'
  if role=='eho': d['expires_at']=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat(timespec='milliseconds').replace('+00:00','Z')
  r=c.post('/api/users',json=d,headers=hdr);assert r.status_code==201,r.json
 reviewer_id=c.get('/api/users',headers=hdr).json
 reviewer_id=next(x['id'] for x in reviewer_id if x['email']=='reviewer@example.test')
 assert c.post('/api/areas/deli/approval-grants',json={'user_id':reviewer_id,'enabled':True},headers=hdr).status_code==204
 manager_email=aliases['manager']['email'] if args.enable_practice_logins else 'manager@example.test'
 manager_token=c.post('/api/login',json={'email':manager_email,'password':pw['manager']}).json['token']
 manager_hdr={'Authorization':'Bearer '+manager_token}
 q={'id':'synthetic-q1','text':'Fictional readiness check','instructions':'Synthetic only','active':True,'mandatory':True,'recurrence':'daily','temperature':False,'note':False,'photo':False,'min':None,'max':None}
 optional_q={**q,'id':'synthetic-optional-q','text':'Fictional optional readiness note','mandatory':False}
 for area in ['deli','bistro-foh']:
  for kind in ['opening','closing']:
   r=c.post(f'/api/areas/{area}/checklists/{kind}',json={'base_version':0,'questions':[q,optional_q],'change':'Synthetic initial version'},headers=manager_hdr);assert r.status_code==202,r.json
   assert c.post(f'/api/areas/{area}/checklist-proposals/{r.json["id"]}/submit',json={},headers=manager_hdr).status_code==200
   assert c.post(f'/api/areas/{area}/checklist-proposals/{r.json["id"]}/decision',json={'decision':'approved','note':'Synthetic initial approval'},headers=hdr).status_code==201
 r=c.post('/api/areas/deli/equipment',json={'name':'Fictional fridge','min_c':0,'max_c':5,'monitoring_frequency':'twice daily','change_reason':'Synthetic initial limits'},headers=manager_hdr);assert r.status_code==201
 assert c.post(f'/api/areas/deli/checklist-proposals/{r.json["proposal_id"]}/submit',json={},headers=manager_hdr).status_code==200
 assert c.post(f'/api/areas/deli/checklist-proposals/{r.json["proposal_id"]}/decision',json={'decision':'approved','note':'Synthetic initial approval'},headers=hdr).status_code==201
 (credential_path).write_text(json.dumps(pw));os.chmod(credential_path,0o600)
app.run(host='127.0.0.1',port=18765,debug=False,threaded=True,use_reloader=False)
