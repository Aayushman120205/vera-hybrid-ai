"""Repeatable official-dataset audit. The official dataset is not edited."""
import sys,json,collections,time,statistics,csv,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT)); sys.path.insert(0,str(ROOT/'tests'))
from composer import compose_with_plan,compose,Suppressed,timestamp,KINDS
import baseline_original as baseline
from bot import Engine,SCOPES
D=ROOT/'official'/'dataset'; P=D/'expanded'
NOW='2026-04-26T10:00:00Z'

def data():
    if not (P/'test_pairs.json').exists(): subprocess.run([sys.executable,str(D/'generate_dataset.py'),'--seed-dir',str(D),'--out',str(P)],check=True)
    return tuple({f.stem:json.loads(f.read_text()) for f in sorted((P/x).glob('*.json'))} for x in ('categories','merchants','customers','triggers'))
def percentile(values,p=.95): return sorted(values)[max(0,min(len(values)-1,int(len(values)*p+.999999)-1))] if values else 0

def main():
    cs,ms,us,ts=data(); pairs=json.loads((P/'test_pairs.json').read_text())['pairs']; by=collections.defaultdict(collections.Counter); out={}; rows=[]; lat=[]; old_count=0; old_lat=[]; canonical=[]; static_rows=[]; sample_old={}; sample_new={}; errors=[]
    for tid,t in ts.items():
        m=ms[t['merchant_id']]; c=cs[m['category_slug']]; u=us.get(t.get('customer_id')); start=time.perf_counter()
        try: old=baseline.compose(c,m,t,u); old_count+=1; sample_old[tid]=old['body']
        except (ValueError,TypeError,KeyError,AttributeError): old=None
        old_lat.append((time.perf_counter()-start)*1000); start=time.perf_counter(); msg=None
        try: msg,_=compose_with_plan(c,m,t,u,timestamp(NOW)); reason='send'; sample_new[tid]=msg['body']; assert set(msg)=={'body','cta','send_as','suppression_key','rationale'}; assert msg['send_as']==('merchant_on_behalf' if u else 'vera')
        except Suppressed as e: reason=str(e)
        except Exception as e: reason='unexpected_error'; errors.append([tid,repr(e)])
        lat.append((time.perf_counter()-start)*1000); out[tid]=(reason,msg); by[t['kind']][reason]+=1; rows.append({'trigger_id':tid,'kind':t['kind'],'scope':t['scope'],'placeholder':bool(t['payload'].get('placeholder')),'baseline_send':bool(old),'result':reason,'message':msg['body'] if msg else ''})
    with (ROOT/'reports'/'trigger_coverage.csv').open('w') as f: w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    # Suppressed records are explicit non-send lines, not fake WhatsApp messages. The official spec has no skip schema.
    with (ROOT/'submission.jsonl').open('w') as f, (ROOT/'reports'/'canonical_eligible.jsonl').open('w') as eligible:
        for pair in pairs:
            tid=pair['trigger_id']; live_reason,_=out[tid]; t=ts[tid]; m=ms[t['merchant_id']]; c=cs[m['category_slug']]; u=us.get(t.get('customer_id'))
            try: msg=compose(c,m,t,u); reason='send'
            except Suppressed as e: reason=str(e); msg=None
            canonical.append({'test_id':pair['test_id'],'kind':ts[tid]['kind'],'live_result':live_reason,'result':reason,'baseline_send':tid in sample_old,'body':msg['body'] if msg else ''})
            record={'test_id':pair['test_id'],**msg} if msg else {'test_id':pair['test_id'],'body':'','cta':'none','send_as':'merchant_on_behalf' if pair['customer_id'] else 'vera','suppression_key':ts[tid]['suppression_key'],'rationale':'SUPPRESSED: '+reason}
            f.write(json.dumps(record,ensure_ascii=False)+'\n')
            if msg: eligible.write(json.dumps(record,ensure_ascii=False)+'\n')
    # Static and live are deliberately different; no live date inferred for standalone calls.
    static_counts=collections.Counter()
    for tid,t in ts.items():
        m=ms[t['merchant_id']]
        try: compose(cs[m['category_slug']],m,t,us.get(t.get('customer_id'))); static_counts['send']+=1
        except Suppressed as e: static_counts[str(e)]+=1
    # Actual full-dataset context ingestion, then 13 judge ticks in five-minute steps.
    from datetime import timedelta
    engine=Engine(); push_ms=[]; tick_ms=[]; all_actions=[]; final_reasons={}
    for scope,coll in zip(SCOPES,(cs,ms,us,ts)):
        for cid,x in coll.items():
            start=time.perf_counter(); status,_=engine.push({'scope':scope,'context_id':cid,'version':1,'payload':x}); push_ms.append((time.perf_counter()-start)*1000); assert status==200
    health=engine.health(); assert health['contexts_loaded']=={'category':5,'merchant':50,'customer':200,'trigger':100}
    for n in range(13):
        start=time.perf_counter(); a=engine.tick((timestamp(NOW)+timedelta(minutes=5*n)).isoformat(),list(ts))['actions']; tick_ms.append((time.perf_counter()-start)*1000); all_actions.extend(a); final_reasons=engine.suppression_reasons.copy(); assert len(a)<=20
    assert len({a['trigger_id'] for a in all_actions})==len(all_actions); assert len({a['conversation_id'] for a in all_actions})==len(all_actions)
    engine.teardown(); engine.store.close()
    stats=lambda a:{'mean_ms':round(statistics.mean(a),3),'p95_ms':round(percentile(a),3),'max_ms':round(max(a),3),'n':len(a)}
    report={'static_counts':dict(static_counts),'dataset_counts':health['contexts_loaded'],'observed_kinds':len(by),'implemented_observed_kinds':len(set(by)&KINDS),'baseline_send':old_count,'new_send':sum(x[0]=='send' for x in out.values()),'baseline_canonical':sum(x['baseline_send'] for x in canonical),'new_canonical':sum(x['result']=='send' for x in canonical),'live_canonical':sum(x['live_result']=='send' for x in canonical),'customer_send':sum(r['result']=='send' and r['scope']=='customer' for r in rows),'per_kind':dict(by),'reasons':dict(collections.Counter(x[0] for x in out.values())),'canonical':canonical,'baseline_compose_latency':stats(old_lat),'compose_latency':stats(lat),'context_push_engine_latency':stats(push_ms),'tick_engine_latency':stats(tick_ms),'full_tick_unique_actions':len(all_actions),'full_tick_customer_actions':sum(a['customer_id'] is not None for a in all_actions),'tick_last_reasons':dict(collections.Counter(final_reasons.values())),'unexpected_errors':errors,'before_after':{tid:{'before':sample_old.get(tid),'after':sample_new.get(tid)} for tid in list(sample_new)}}
    (ROOT/'reports'/'evaluation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)); print(json.dumps({k:v for k,v in report.items() if k not in ('canonical','per_kind','before_after')},indent=2)); assert not errors
if __name__=='__main__': main()
