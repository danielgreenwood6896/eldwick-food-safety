"""Synthetic loopback HTTP integration test; not a TLS or browser-install test."""
import json
import secrets
import sqlite3
import threading
import urllib.request
from datetime import datetime
from werkzeug.serving import make_server
from server.core import bootstrap, create_app

def test_separate_http_clients_share_authoritative_record(tmp_path):
    path=str(tmp_path/'http.sqlite3'); app=create_app({'TESTING':True,'DATABASE':path})
    pw=secrets.token_urlsafe(24); con=sqlite3.connect(path,isolation_level=None)
    bootstrap(con,'admin-http@example.test','Synthetic admin',pw); con.close()
    server=make_server('127.0.0.1',0,app,threaded=True); worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    base=f'http://127.0.0.1:{server.server_port}/api'
    def call(method,path,data=None,token=None):
        headers={'Content-Type':'application/json'}
        if token: headers['Authorization']='Bearer '+token
        req=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers=headers,method=method)
        with urllib.request.urlopen(req,timeout=5) as r: return json.load(r)
    try:
        admin=call('POST','/login',{'email':'admin-http@example.test','password':pw})['token']
        staff_pw=secrets.token_urlsafe(24)
        call('POST','/users',{'email':'staff-http@example.test','display_name':'Synthetic staff','role':'staff','password':staff_pw,'areas':['deli']},admin)
        staff=call('POST','/login',{'email':'staff-http@example.test','password':staff_pw})['token']
        manager_pw=secrets.token_urlsafe(24)
        manager_id=call('POST','/users',{'email':'manager-http@example.test','display_name':'Synthetic manager','role':'manager','password':manager_pw,'areas':['deli']},admin)['id']
        manager=call('POST','/login',{'email':'manager-http@example.test','password':manager_pw})['token']
        eq=call('POST','/areas/deli/equipment',{'name':'Synthetic fridge','max_c':5,'change_reason':'Synthetic initial limit'},manager)
        call('POST','/areas/deli/checklist-proposals/'+eq['proposal_id']+'/submit',{},manager)
        call('POST','/areas/deli/checklist-proposals/'+eq['proposal_id']+'/decision',{'decision':'approved','note':'Synthetic independent review'},admin)
        unit=eq['id']
        saved=call('POST','/areas/deli/records',{'activity':'temperature','data':{'equipment_id':unit,'temperature_c':3}},staff)
        date=datetime.now().date().isoformat()
        viewed=call('GET',f'/areas/deli/records?from={date}&to={date}',token=admin)
        assert viewed['records'][0]['id']==saved['id']
        assert viewed['records'][0]['display_name']=='Synthetic staff'
    finally:
        server.shutdown();worker.join(timeout=5)
