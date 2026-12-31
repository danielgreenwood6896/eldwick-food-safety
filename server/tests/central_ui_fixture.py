"""Start a private loopback-only server with random synthetic credentials.

Run from the repository root with a new private directory as the sole argument.
The credentials.json and SQLite files must stay outside the repository.
"""
import os,sys,json,secrets,sqlite3
from datetime import datetime,timedelta,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from server.core import bootstrap,create_app
p=Path(sys.argv[1]).resolve(); assert p.is_dir() and not any(p.iterdir()), 'Use a new empty private directory'; app=create_app({'TESTING':True,'DATABASE':str(p/'test.sqlite3')})
pw={x:secrets.token_urlsafe(18) for x in ['admin','manager','staff','eho']}
con=sqlite3.connect(str(p/'test.sqlite3'),isolation_level=None);bootstrap(con,'admin@example.test','Synthetic admin',pw['admin']);con.close()
c=app.test_client();tok=c.post('/api/login',json={'email':'admin@example.test','password':pw['admin']}).json['token']; hdr={'Authorization':'Bearer '+tok}
for role,areas in [('manager',['deli','bistro-foh']),('staff',['deli']),('eho',['deli'])]:
 d={'email':role+'@example.test','display_name':'Synthetic '+role,'password':pw[role],'role':role,'areas':areas}
 if role=='eho': d['expires_at']=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat(timespec='milliseconds').replace('+00:00','Z')
 r=c.post('/api/users',json=d,headers=hdr);assert r.status_code==201,r.json
q={'id':'synthetic-q1','text':'Fictional readiness check','instructions':'Synthetic only','active':True,'mandatory':True,'recurrence':'daily','temperature':False,'note':False,'photo':False,'min':None,'max':None}
for area in ['deli','bistro-foh','bistro-boh','creamery']:
 for kind in ['opening','closing']:
  r=c.post(f'/api/areas/{area}/checklists/{kind}',json={'base_version':0,'questions':[q],'change':'Synthetic initial version'},headers=hdr);assert r.status_code==201,r.json
r=c.post('/api/areas/deli/equipment',json={'name':'Fictional fridge','min_c':0,'max_c':5},headers=hdr);assert r.status_code==201
(p/'credentials.json').write_text(json.dumps(pw));os.chmod(p/'credentials.json',0o600)
app.run(host='127.0.0.1',port=18765,debug=False,threaded=True,use_reloader=False)
