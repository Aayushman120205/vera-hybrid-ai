"""Smoke-check all endpoints on a running local or authorized test instance."""
import os,json,httpx,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]));from evaluate import data,NOW
BASE=os.environ.get('BASE_URL','http://127.0.0.1:8000');c,m,u,t=data();tr=next(x for x in t.values() if x['kind']=='perf_dip' and not x['payload'].get('placeholder'));mer=m[tr['merchant_id']];cat=c[mer['category_slug']]
with httpx.Client(base_url=BASE,timeout=10) as client:
 for path in ('/v1/healthz','/v1/metadata'):
  r=client.get(path);r.raise_for_status();print(path,r.status_code)
 for scope,payload,key in [('category',cat,'slug'),('merchant',mer,'merchant_id'),('trigger',tr,'id')]:
  r=client.post('/v1/context',json={'scope':scope,'context_id':payload[key],'version':1,'payload':payload,'delivered_at':NOW});r.raise_for_status();assert r.json()['accepted'];print('/v1/context',scope,r.status_code)
 r=client.post('/v1/tick',json={'now':NOW,'available_triggers':[tr['id']]});r.raise_for_status();a=r.json()['actions'][0];print('/v1/tick',r.status_code)
 r=client.post('/v1/reply',json={'conversation_id':a['conversation_id'],'merchant_id':mer['merchant_id'],'customer_id':None,'from_role':'merchant','message':'Yes please send it','received_at':'2026-04-26T10:01:00Z','turn_number':1});r.raise_for_status();assert r.json()['action']=='send';print('/v1/reply',r.status_code)
 r=client.post('/v1/teardown');r.raise_for_status();assert r.json()['cleared'];print('/v1/teardown',r.status_code)
