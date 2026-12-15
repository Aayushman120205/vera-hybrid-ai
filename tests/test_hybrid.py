"""Real HTTP adapter serialization via MockTransport; no live provider credentials needed."""
import asyncio,copy,json,time,unittest
from dataclasses import replace
import httpx
from ai.config import Config
from ai.providers import Provider,ProviderError
from ai.runtime import Runtime
from ai.planner import valid_proactive,valid_reply,plan_data,proactive,reply_plan,redact,BRIDGES
from bot import Engine,hybrid_tick,hybrid_reply
from composer import compose_with_plan,Suppressed,build_plan
from intent import classify
from templates import render
from temporal import digest_timing_reason
from test_bot import custom,seed,matching,NOW,NOWDT,envelope,time_at,C,M,T,U

CFG=Config(mode='hybrid',provider='gemini',model='synthetic-test-model',key='mock-test-key',timeout=.5,retries=0,concurrency=3,deadline=1)
PRO={'strategy':'effort','order':['hook','value'],'bridge':'attention','cta':'share'}
REP={'intent':'objection','strategy':'practical','bridge':'ack'}
class Fake:
    def __init__(self,result=None,delay=0,error=None):self.result=result;self.delay=delay;self.error=error;self.calls=[];self.active=0;self.peak=0;self.started=asyncio.Event()
    async def generate(self,system,data):
        self.calls.append(copy.deepcopy(data));self.active+=1;self.peak=max(self.peak,self.active);self.started.set()
        try:
            if self.delay:await asyncio.sleep(self.delay)
            if self.error:raise self.error
            v=self.result
            if callable(v):v=v(data)
            return copy.deepcopy(v),(20,10)
        finally:self.active-=1

def auto_plan(data):
    if 'facts' in data:return {'strategy':'practical','order':list(data['facts']),'bridge':'attention','cta':next(iter(data['ctas']))}
    return REP

def setup(e,k='perf_dip',slug='dentists',scope='merchant',p=None):
    c,m,t,u=custom(k,slug,scope,p if p is not None else {'placeholder':True});m['identity']['language_pref']='en'
    if k=='perf_dip':m['performance']['delta_7d']={'calls_pct':-.4}
    for typ,v in [('category',c),('merchant',m),('trigger',t),('customer',u)]:
        if v:assert e.push(envelope(typ,v))[0]==200
    return c,m,t,u

def incoming(a,msg,turn=1):return {'conversation_id':a['conversation_id'],'merchant_id':a['merchant_id'],'customer_id':a['customer_id'],'from_role':'customer' if a['customer_id'] else 'merchant','message':msg,'turn_number':turn,'received_at':time_at(turn)}

class HybridIntegration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):self.e=Engine();self.fake=Fake(auto_plan);self.r=Runtime(CFG,self.fake)
    async def asyncTearDown(self):self.e.teardown();self.e.store.close();self.r.clear()
    async def test_tick_model_selected_frame(self):
        c,m,t,u=setup(self.e);a=(await hybrid_tick(self.e,self.r,NOW,[t['id']]))['actions'][0];self.assertIn('Something caught my attention.',a['body']);self.assertIn('40%',a['body']);self.assertIn(m['identity']['name'],a['body']);self.assertEqual(render(a['template_params']),a['body']);self.assertEqual(self.e.state['conversations'][a['conversation_id']]['last_body'],a['body']);self.assertEqual(len(self.fake.calls),1);self.assertNotIn(m['identity']['name'],json.dumps(self.fake.calls[0]));self.assertEqual((await hybrid_tick(self.e,self.r,NOW,[t['id']]))['actions'],[])
    async def test_customer_skips_provider(self):
        c,m,t,u=setup(self.e,'appointment_tomorrow','salons','customer',{'appointment_at':'2026-04-27T12:00:00+05:30'});a=(await hybrid_tick(self.e,self.r,NOW,[t['id']]))['actions'][0];self.assertEqual(a['customer_id'],u['customer_id']);r=await hybrid_reply(self.e,self.r,incoming(a,'Please reschedule my appointment'));self.assertIn('not been changed',r['body']);self.assertEqual(len(self.fake.calls),0)
    async def test_consent_revocation_during_tick(self):
        c,m,t,u=setup(self.e,'appointment_tomorrow','salons','customer',{'appointment_at':'2026-04-27T12:00:00+05:30'});c2,m2,t2,u2=setup(self.e,'perf_dip','dentists');self.fake.delay=.08;pending=asyncio.create_task(hybrid_tick(self.e,self.r,NOW,[t['id'],t2['id']]));await self.fake.started.wait();u['consent']['scope']=[];self.e.push(envelope('customer',u,2));a=(await pending)['actions'];self.assertTrue(all(x['customer_id'] is None for x in a));self.assertEqual(self.r.stats['revision_conflicts'],1)
    async def test_context_change_during_tick(self):
        c,m,t,u=setup(self.e);self.fake.delay=.08;pending=asyncio.create_task(hybrid_tick(self.e,self.r,NOW,[t['id']]));await self.fake.started.wait();m['performance']['delta_7d']['calls_pct']=-.61;self.e.push(envelope('merchant',m,2));a=(await pending)['actions'][0];self.assertIn('61%',a['body']);self.assertNotIn('40%',a['body']);self.assertEqual(self.r.stats['revision_conflicts'],1)
    async def test_two_ticks_no_duplicate(self):
        c,m,t,u=setup(self.e);self.fake.delay=.04;rs=await asyncio.gather(*[hybrid_tick(self.e,self.r,NOW,[t['id']]) for _ in range(4)]);self.assertEqual(sum(len(x['actions']) for x in rs),1)
    async def test_reply_plan_and_idempotency(self):
        c,m,t,u=setup(self.e);a=(await hybrid_tick(self.e,self.r,NOW,[t['id']]))['actions'][0];x=incoming(a,'I am hesitant about this');out=await hybrid_reply(self.e,self.r,x);self.assertEqual(out['action'],'send');self.assertIn('I understand.',out['body']);self.assertEqual(self.e.state['conversations'][a['conversation_id']]['intent'],'objection');n=len(self.fake.calls);self.assertEqual(await hybrid_reply(self.e,self.r,x),out);self.assertEqual(len(self.fake.calls),n)
    async def test_explicit_accept_delivers_without_provider(self):
        c,m,t,u=setup(self.e);a=(await hybrid_tick(self.e,self.r,NOW,[t['id']]))['actions'][0];n=len(self.fake.calls);out=await hybrid_reply(self.e,self.r,incoming(a,'Yes, please send it'));self.assertIn('Check',out['body']);self.assertEqual(len(self.fake.calls),n)
    async def test_optout_never_routes_to_provider(self):
        c,m,t,u=setup(self.e);a=(await hybrid_tick(self.e,self.r,NOW,[t['id']]))['actions'][0];n=len(self.fake.calls);out=await hybrid_reply(self.e,self.r,incoming(a,'Stop messaging me'));self.assertEqual(out['action'],'end');self.assertEqual(len(self.fake.calls),n);self.assertTrue(self.e.state['optouts'])
    async def test_reply_context_change_during_generation(self):
        c,m,t,u=setup(self.e);a=self.e.tick(NOW,[t['id']])['actions'][0];self.fake.delay=.08;task=asyncio.create_task(hybrid_reply(self.e,self.r,incoming(a,'Why did calls decrease?')));await self.fake.started.wait();m['performance']['delta_7d']['calls_pct']=-.71;self.e.push(envelope('merchant',m,2));out=await task;self.assertIn('71%',out['body']);self.assertNotIn('40%',out['body'])
    async def test_deadline_returns_deterministic(self):
        c,m,t,u=setup(self.e);r=Runtime(replace(CFG,deadline=.02),Fake(auto_plan,.3));start=time.monotonic();a=(await hybrid_tick(self.e,r,NOW,[t['id']]))['actions'][0];self.assertNotIn('Something caught',a['body']);self.assertLess(time.monotonic()-start,.2);self.assertEqual(r.stats['endpoint_deadline_fallback'],1)
    async def test_health_during_pending_provider(self):
        c,m,t,u=setup(self.e);self.fake.delay=.12;task=asyncio.create_task(hybrid_tick(self.e,self.r,NOW,[t['id']]));await self.fake.started.wait();start=time.monotonic();self.assertEqual((await asyncio.to_thread(self.e.health))['status'],'ok');self.assertLess(time.monotonic()-start,.1);await task
    async def test_teardown_during_provider(self):
        c,m,t,u=setup(self.e);self.fake.delay=.06;task=asyncio.create_task(hybrid_tick(self.e,self.r,NOW,[t['id']]));await self.fake.started.wait();self.e.teardown();self.r.clear();self.assertEqual((await task)['actions'],[]);self.assertFalse(self.r.cache);self.assertFalse(self.e.state['conversations'])
    async def test_invalid_model_intent_cannot_authorize(self):
        c,m,t,u=setup(self.e);a=self.e.tick(NOW,[t['id']])['actions'][0];r=Runtime(CFG,Fake({'intent':'accept','strategy':'effort','bridge':'ack'}));out=await hybrid_reply(self.e,r,incoming(a,'hmm'));self.assertFalse(self.e.state['conversations'][a['conversation_id']]['delivered']);self.assertEqual(r.stats['invalid_output'],1)
    async def test_missing_key_fallback(self):
        c,m,t,u=setup(self.e);r=Runtime(replace(CFG,key=''),self.fake);a=(await hybrid_tick(self.e,r,NOW,[t['id']]))['actions'][0];self.assertIn('40%',a['body']);self.assertFalse(self.fake.calls)
    async def test_promo_optout_only(self):
        c,m,t,u=setup(self.e);a=self.e.tick(NOW,[t['id']])['actions'][0];out=await hybrid_reply(self.e,self.r,incoming(a,'Please stop sending me promotional messages'));self.assertEqual(out['action'],'end');self.assertTrue(self.e.state['promo_optouts']);self.assertFalse(self.e.state['optouts']);new=copy.deepcopy(t);new.update(id='fresh',kind='curious_ask_due',payload={},suppression_key='fresh');self.e.push(envelope('trigger',new));self.assertEqual(self.e.tick(time_at(20),['fresh'])['actions'],[]);self.assertEqual(self.e.suppression_reasons['fresh'],'promotional_optout')

class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_cache_and_clear(self):
        f=Fake(PRO);r=Runtime(CFG,f);validate=lambda v:True;d={'x':1};self.assertEqual(await r.ask('proactive',d,validate),PRO);self.assertEqual(await r.ask('proactive',d,validate),PRO);self.assertEqual(len(f.calls),1);self.assertEqual(r.stats['cache_hits'],1);r.clear();self.assertFalse(r.cache);await r.ask('proactive',d,validate);self.assertEqual(len(f.calls),2)
    async def test_cache_key_changes_with_evidence(self):
        f=Fake(PRO);r=Runtime(CFG,f);await r.ask('proactive',{'metric':12},lambda v:True);await r.ask('proactive',{'metric':13},lambda v:True);self.assertEqual(len(f.calls),2)
    async def test_circuit_breaker(self):
        f=Fake(error=ProviderError(503));r=Runtime(CFG,f)
        for i in range(4):self.assertIsNone(await r.ask('proactive',{'i':i},lambda v:True))
        self.assertEqual(len(f.calls),3);self.assertEqual(r.stats['circuit_fallback'],1)
    async def test_hard_timeout(self):
        f=Fake(PRO,.3);r=Runtime(replace(CFG,timeout=.03),f);self.assertIsNone(await r.ask('proactive',{},lambda v:True));self.assertEqual(r.stats['timeouts'],1);self.assertEqual(f.active,0)
    async def test_bounded_parallelism(self):
        f=Fake(PRO,.03);r=Runtime(replace(CFG,concurrency=2),f);await asyncio.gather(*[r.ask('proactive',{'i':i},lambda v:True) for i in range(8)]);self.assertEqual(f.peak,2);self.assertEqual(len(f.calls),8)
    async def test_retry_429(self):
        class Flaky(Fake):
            async def generate(self,system,data):
                if not self.calls:self.calls.append(data);raise ProviderError(429)
                return await super().generate(system,data)
        f=Flaky(PRO);r=Runtime(replace(CFG,retries=1),f);self.assertEqual(await r.ask('proactive',{},lambda v:True),PRO);self.assertEqual(r.stats['calls'],2)
    async def test_no_retry_invalid_key(self):
        f=Fake(error=ProviderError(401));r=Runtime(replace(CFG,retries=2),f);self.assertIsNone(await r.ask('proactive',{},lambda v:True));self.assertEqual(len(f.calls),1)
    async def test_invalid_output_not_cached(self):
        f=Fake({'unexpected':'invented'});r=Runtime(CFG,f);self.assertIsNone(await r.ask('proactive',{},lambda v:False));self.assertFalse(r.cache)
    async def test_cancel_releases_slot(self):
        f=Fake(PRO,.2);r=Runtime(replace(CFG,concurrency=1),f);task=asyncio.create_task(r.ask('proactive',{},lambda v:True));await f.started.wait();task.cancel();with_cancel=False
        try:await task
        except asyncio.CancelledError:with_cancel=True
        self.assertTrue(with_cancel);self.assertTrue(r.slots.acquire(blocking=False));r.slots.release()

class ProviderTests(unittest.IsolatedAsyncioTestCase):pass

def provider_case(name):
    async def test(self):
        def handle(req):
            self.assertEqual(req.method,'POST');body=json.loads(req.content);self.assertNotIn('mock-test-key',str(body))
            if name=='gemini':self.assertEqual(req.url.host,'generativelanguage.googleapis.com');self.assertEqual(req.headers['x-goog-api-key'],'mock-test-key');self.assertEqual(body['generationConfig']['responseMimeType'],'application/json');d={'candidates':[{'content':{'parts':[{'text':json.dumps(PRO)}]}}],'usageMetadata':{'promptTokenCount':9,'candidatesTokenCount':5}}
            elif name=='anthropic':self.assertEqual(req.url.host,'api.anthropic.com');self.assertEqual(req.headers['x-api-key'],'mock-test-key');d={'content':[{'type':'text','text':json.dumps(PRO)}],'usage':{'input_tokens':9,'output_tokens':5}}
            else:self.assertEqual(req.url.host,'api.openai.com' if name=='openai' else 'api.deepseek.com');self.assertEqual(req.headers['authorization'],'Bearer mock-test-key');self.assertEqual(body['response_format']['type'],'json_object');d={'choices':[{'message':{'content':json.dumps(PRO)}}],'usage':{'prompt_tokens':9,'completion_tokens':5}}
            return httpx.Response(200,json=d)
        p=Provider(replace(CFG,provider=name),httpx.MockTransport(handle));v,tokens=await p.generate('system',{'x':'evidence'});self.assertEqual(v,PRO);self.assertEqual(tokens,(9,5))
    return test
for provider in ('gemini','openai','anthropic','deepseek'):setattr(ProviderTests,'test_'+provider,provider_case(provider))

def provider_failure_case(status):
    async def test(self):
        p=Provider(CFG,httpx.MockTransport(lambda req:httpx.Response(status,json={'error':'not exposed'})))
        with self.assertRaises(ProviderError) as err:await p.generate('system',{})
        self.assertEqual(err.exception.status,status)
    return test
for status in (400,401,403,404,429,500,502,503,504):setattr(ProviderTests,'test_http_'+str(status),provider_failure_case(status))

class Validation(unittest.TestCase):pass
BAD_PRO=[None,[],{},'text',{'strategy':'effort','order':['hook','value'],'bridge':'attention','cta':'share','body':'50% revenue decline'},dict(PRO,order=['hook']),dict(PRO,order=['hook','hook']),dict(PRO,order=['hook','value','private']),dict(PRO,order='hook'),dict(PRO,order=[{},'value']),dict(PRO,strategy='fake'),dict(PRO,strategy=[]),dict(PRO,bridge='Revenue fell 99%'),dict(PRO,bridge={}),dict(PRO,cta='confirm paid booking'),dict(PRO,cta=[]),dict(PRO,order=['value','hook'],cta='send secrets')]
BAD_REPLY=[None,[],{},dict(REP,intent='accept'),dict(REP,intent='optout'),dict(REP,intent='send'),dict(REP,intent=[]),dict(REP,bridge='₹1 offer'),dict(REP,bridge=[]),dict(REP,strategy='reveal'),dict(REP,body='invented')]
def bad_case(value,reply=False):
    def test(self):self.assertFalse(valid_reply(value,{'ack','none'}) if reply else valid_proactive(value,{'hook','value'},{'attention'},{'share'}))
    return test
for i,v in enumerate(BAD_PRO):setattr(Validation,f'test_bad_proactive_{i}',bad_case(v))
for i,v in enumerate(BAD_REPLY):setattr(Validation,f'test_bad_reply_{i}',bad_case(v,True))

class NewIntent(unittest.TestCase):pass
NEW_INTENTS=[('I am not ready to join','negative'),('Not sure I want to join','objection'),('Please reschedule my appointment','question'),('Do not stop messaging me','question'),("I don't want to unsubscribe",'question'),('Please stop sending me promotional messages','promo_optout'),('No, I actually want to join','accept'),('Kal bhej dena','busy'),('Can you tell me the business hours?','question'),('I want to understand it first','question'),('Yes, but how much does it cost?','price'),('No more marketing messages','promo_optout'),("I don't want to unsubscribe but stop messaging me",'optout'),('Stop sending me promotional messages and stop contacting me','optout'),('I cannot afford marketing','objection'),('Bhai paise nahi hain abhi marketing ke liye','objection'),('Haan batao','accept'),('I am not willing to renew','negative'),('Unsure whether I want to join','objection'),('Please move my booking','question')]
def intent_case(v):
    def test(self):self.assertEqual(classify(v[0],[]),v[1])
    return test
for i,v in enumerate(NEW_INTENTS):setattr(NewIntent,f'test_case_{i}',intent_case(v))

class Publication(unittest.TestCase):
    def test_official_future_research(self):
        t=seed('research_digest');c,m,u=matching(t);self.assertRaisesRegex(Suppressed,'digest_not_yet_published',compose_with_plan,c,m,t,u,NOWDT);self.assertTrue(compose_with_plan(c,m,t,u,None)[0]['body'])
    def test_publication_date_future(self):self.assertEqual(digest_timing_reason({'published_at':'2026-05-01','source':'journal'},'research_digest',NOWDT),'digest_not_yet_published')
    def test_source_date_future(self):self.assertEqual(digest_timing_reason({'source':'Circular 2026-11-04'},'regulation_change',NOWDT),'digest_not_yet_published')
    def test_month_year_future(self):self.assertEqual(digest_timing_reason({'source':'Journal October 2026'},'research_digest',NOWDT),'digest_not_yet_published')
    def test_future_effective_date_not_publication(self):self.assertIsNone(digest_timing_reason({'source':'Circular 2026-04-01','title':'Effective 2026-11-04'},'regulation_change',NOWDT))
    def test_invalid_pub_date(self):self.assertEqual(digest_timing_reason({'published_date':'bad'},'research_digest',NOWDT),'digest_publication_invalid')
    def test_future_event_in_window(self):self.assertIsNone(digest_timing_reason({'source':'calendar','date':'2026-05-01'},'cde_opportunity',NOWDT))
    def test_future_event_far(self):self.assertEqual(digest_timing_reason({'source':'calendar','date':'2026-11-04'},'cde_opportunity',NOWDT),'education_event_outside_window')
    def test_redaction(self):
        c,m,t,u=custom('perf_dip');x=redact(m['identity']['name']+' '+m['identity']['owner_first_name']+' test@example.com 9876543210 https://example.org',m);self.assertNotIn(m['identity']['name'],x);self.assertNotIn('test@example.com',x);self.assertNotIn('9876543210',x);self.assertNotIn('https://',x)

if __name__=='__main__':unittest.main()

class SemanticRouting(unittest.IsolatedAsyncioTestCase):
    async def test_model_understands_indirect_budget_objection(self):
        e=Engine()
        try:
            c,m,t,u=setup(e);a=e.tick(NOW,[t['id']])['actions'][0];f=Fake(dict(REP,topic='budget'));r=Runtime(CFG,f);msg='Every rupee is spoken for this month';self.assertEqual(classify(msg,[]),'uncertain');out=await hybrid_reply(e,r,incoming(a,msg));self.assertIn('No need to commit to paid advertising',out['body']);self.assertFalse(e.state['conversations'][a['conversation_id']]['delivered']);self.assertEqual(len(f.calls),1)
        finally:e.teardown();e.store.close()
    async def test_surface_linebreaks_and_exact_template(self):
        e=Engine()
        try:
            c,m,t,u=setup(e);v=dict(PRO,surface='[greeting] [bridge] [hook]\n\n[value]\n[cta]');r=Runtime(CFG,Fake(v));out=(await hybrid_tick(e,r,NOW,[t['id']]))['actions'][0];self.assertIn('\n\n',out['body']);self.assertIn('40%',out['body']);self.assertEqual(render(out['template_params']),out['body'])
        finally:e.teardown();e.store.close()
    async def test_teardown_and_new_session_not_old_tick(self):
        e=Engine()
        try:
            c,m,t,u=setup(e);f=Fake(auto_plan,.06);r=Runtime(CFG,f);task=asyncio.create_task(hybrid_tick(e,r,NOW,[t['id']]));await f.started.wait();e.teardown();r.clear();setup(e);self.assertEqual((await task)['actions'],[]);self.assertEqual(len(e.state['sent']),0)
        finally:e.teardown();e.store.close()
    async def test_scoped_cache(self):
        f=Fake(PRO);r=Runtime(CFG,f);await r.ask('proactive',{},lambda v:True,'version1');await r.ask('proactive',{},lambda v:True,'version2');self.assertEqual(len(f.calls),2)

class SurfaceValidation(unittest.TestCase):pass
SURFACES=[('[greeting] [bridge] [hook] [value] [cta]',True),('[greeting] [hook]\n\n[value] [bridge] [cta]',True),('[greeting] [bridge] [hook] [cta]',False),('[greeting] [bridge] [hook] [value] [cta] revenue down 90%',False),('[greeting] [bridge] [value] [hook] [cta]',False),('[greeting] [bridge] [hook] [value] [cta] [cta]',False),('[greeting] [bridge] [hook] [value] [cta]\t',False),('[greeting] [bridge] [hook] [value] [cta]\n\n\n',False),('[greeting] [bridge] [hook] [value] [unknown] [cta]',False)]
def surface_case(v):
    def test(self):self.assertEqual(valid_proactive(dict(PRO,surface=v[0]),{'hook','value'},{'attention'},{'share'}),v[1])
    return test
for i,v in enumerate(SURFACES):setattr(SurfaceValidation,f'test_{i}',surface_case(v))

class HybridHTTP(unittest.TestCase):
    def test_full_http_contract_with_mock_provider(self):
        import bot
        from fastapi.testclient import TestClient
        old,oldr=bot.engine,bot.runtime;bot.engine=Engine();bot.runtime=Runtime(CFG,Fake(auto_plan))
        try:
            with TestClient(bot.app) as client:
                c,m,t,u=custom('perf_dip',p={'placeholder':True});m['identity']['language_pref']='en';m['performance']['delta_7d']={'calls_pct':-.4}
                for scope,v in [('category',c),('merchant',m),('trigger',t)]:self.assertEqual(client.post('/v1/context',json=envelope(scope,v)).status_code,200)
                self.assertIn('guarded hybrid',client.get('/v1/metadata').json()['model']);self.assertEqual(client.get('/v1/healthz').json()['contexts_loaded']['trigger'],1)
                response=client.post('/v1/tick',json={'now':NOW,'available_triggers':[t['id']]});self.assertEqual(response.status_code,200);a=response.json()['actions'][0];self.assertIn('Something caught',a['body']);self.assertEqual(client.post('/v1/reply',json=incoming(a,'Yes, please send it')).json()['action'],'send');self.assertTrue(client.post('/v1/teardown').json()['cleared']);self.assertFalse(bot.runtime.cache)
        finally:bot.engine.store.close();bot.engine,bot.runtime=old,oldr

class AdditionalSafety(unittest.IsolatedAsyncioTestCase):
    async def test_cache_revalidated(self):
        f=Fake(PRO);r=Runtime(CFG,f);self.assertIsNotNone(await r.ask('proactive',{},lambda v:True));self.assertIsNone(await r.ask('proactive',{},lambda v:False));self.assertFalse(r.cache);self.assertEqual(len(f.calls),2)
    async def test_publication_timestamp_later_same_day(self):
        self.assertEqual(digest_timing_reason({'published_at':'2026-04-26T12:00:00Z'},'research_digest',NOWDT),'digest_not_yet_published');self.assertIsNone(digest_timing_reason({'published_at':'2026-04-26T09:00:00Z'},'research_digest',NOWDT))
