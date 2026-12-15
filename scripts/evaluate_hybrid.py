"""60-minute local protocol simulation and paired output audit.
Default uses a mock model planner. --real makes real commercial LLM calls only
with explicit hybrid configuration; can incur provider cost. No official score.
"""
import argparse,asyncio,collections,copy,json,statistics,sys,time
from pathlib import Path
from datetime import timedelta
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from evaluate import data,NOW,percentile
from bot import Engine,SCOPES,hybrid_tick,hybrid_reply
from composer import timestamp,compose_with_plan,Suppressed
from ai.config import Config
from ai.runtime import Runtime
from templates import render

class MockPlanner:
    """An explicitly synthetic model double, not a measure of real LLM quality."""
    async def generate(self,system,data):
        if 'facts' in data:
            order=list(data['facts']);bridge='attention' if data['trigger'] not in {'milestone_reached'} else 'review';cta='share' if 'share' in data['ctas'] else 'preserve'
            return {'strategy':'practical','order':order,'bridge':bridge,'cta':cta,'surface':'[greeting] [bridge] '+ ' '.join('['+k+']' for k in order)+'\n[cta]'},(0,0)
        # Only simulation of provider routing, not a semantic-quality benchmark.
        return {'intent':'objection','strategy':'practical','bridge':'ack','topic':'budget' if 'rupee' in data['reply'].lower() else 'general'},(0,0)

def metrics(values):
    return {'n':len(values),'mean_ms':round(statistics.mean(values),3) if values else None,'p95_ms':round(percentile(values),3) if values else None,'p99_ms':round(percentile(values,.99),3) if values else None,'max_ms':round(max(values),3) if values else None}

async def scenario(runtime):
    cs,ms,us,ts=data();e=Engine();all_actions={};times=[];replies=[];push_ms=[]
    try:
        for scope,coll in zip(SCOPES,(cs,ms,us)):
            for cid,p in coll.items():
                start=time.perf_counter();code,_=e.push({'scope':scope,'context_id':cid,'version':1,'payload':p});push_ms.append(1000*(time.perf_counter()-start));assert code==200
        warmup=e.health()['contexts_loaded'];assert warmup=={'category':5,'merchant':50,'customer':200,'trigger':0}
        for tid,p in ts.items():
            start=time.perf_counter();code,_=e.push({'scope':'trigger','context_id':tid,'version':1,'payload':p});push_ms.append(1000*(time.perf_counter()-start));assert code==200
        for i in range(13):
            start=time.perf_counter();rs=await hybrid_tick(e,runtime,(timestamp(NOW)+timedelta(minutes=5*i)).isoformat(),list(ts));times.append(1000*(time.perf_counter()-start));assert len(rs['actions'])<=20
            for a in rs['actions']:
                assert a['trigger_id'] not in all_actions;assert a['body'] and render(a['template_params'])==a['body'];all_actions[a['trigger_id']]=a
        # Five-turn replay only for representative merchant performance action. Model is never allowed to authorize.
        a=next((v for v in all_actions.values() if ts[v['trigger_id']]['kind']=='perf_dip' and not v['customer_id']),None)
        if a:
            for i,msg in enumerate(['Every rupee is spoken for this month','What can I check?','Yes, please send it','What is the source?','Thanks'],1):
                x={'conversation_id':a['conversation_id'],'merchant_id':a['merchant_id'],'customer_id':None,'from_role':'merchant','turn_number':i,'received_at':(timestamp(NOW)+timedelta(minutes=60+i)).isoformat(),'message':msg};out=await hybrid_reply(e,runtime,x);replies.append({'user':msg,'result':out})
        counts=e.health()['contexts_loaded'];assert counts=={'category':5,'merchant':50,'customer':200,'trigger':100}
        return {'warmup':warmup,'context_counts':counts,'actions':all_actions,'tick_latency':metrics(times),'push_latency':metrics(push_ms),'unique_actions':len(all_actions),'customer_actions':sum(a['customer_id'] is not None for a in all_actions.values()),'replay':replies,'runtime_stats':dict(runtime.stats)}
    finally:e.teardown();e.store.close()

async def main(real=False):
    config=Config.from_env()
    if real and not config.enabled:raise SystemExit('Real evaluation requires AI_MODE=hybrid or llm_evaluation, LLM_MODEL and LLM_API_KEY. No call made.')
    deterministic=await scenario(Runtime(Config()))
    runtime=Runtime(config) if real else Runtime(Config(mode='hybrid',provider='gemini',model='synthetic-test-model',key='mock-only',timeout=2,deadline=5),MockPlanner())
    hybrid=await scenario(runtime);mode='real_provider' if real else 'mock_provider'
    a=deterministic.pop('actions');b=hybrid.pop('actions');assert set(a)==set(b)
    pairs=[{'trigger_id':k,'before':a[k]['body'],'after':b[k]['body'],'changed':a[k]['body']!=b[k]['body'],'recipient':'customer' if a[k]['customer_id'] else 'merchant'} for k in sorted(a)]
    report={'mode':mode,'official_score':None,'deterministic':deterministic,'hybrid':hybrid,'paired_message_count':len(pairs),'changed_message_count':sum(p['changed'] for p in pairs),'paired_outputs':pairs,'notes':'Mock outputs only demonstrate orchestration and guardrails; no real model quality, API latency or cost can be inferred.' if not real else 'Real provider results; not official scoring. Provider usage fields may omit tokens.'}
    dest=ROOT/'reports'/('hybrid_real.json' if real else 'hybrid_mock.json');dest.write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in report.items() if k!='paired_outputs'},ensure_ascii=False,indent=2))
    if not real:
        lines=['# Deterministic vs mocked hybrid — paired outputs','These are actual local outputs with a scripted model double, not evidence of real-model quality. Same eligible triggers in both runs.']
        for p in pairs:lines.extend(['\n## '+p['trigger_id'],'**Deterministic:** '+p['before'],'','**Mock hybrid:** '+p['after']])
        (ROOT/'reports'/'hybrid_before_after.md').write_text('\n'.join(lines))
    runtime.clear()
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--real',action='store_true',help='Make billable commercial LLM requests');args=parser.parse_args();asyncio.run(main(args.real))
