"""Vera challenge API. All operational decisions use supplied simulated time."""
import os,time,json,hashlib,uuid,sqlite3,re,copy,asyncio
from datetime import datetime,timezone,timedelta
from threading import RLock
from fastapi import FastAPI,Request
from fastapi.responses import JSONResponse
from composer import compose,compose_with_plan,build_plan,eligible_customer,Suppressed,timestamp,kind,num,text,obj,taboo
from conversation import classify,response_for
from storage import StateStore
from starlette.concurrency import run_in_threadpool
from ai.runtime import Runtime
from ai.planner import proactive,reply_plan
from templates import template_for

PROMO_KINDS={"festival_upcoming","customer_lapsed_soft","customer_lapsed_hard","winback_eligible","active_planning_intent","category_trend_movement","category_seasonal","curious_ask_due","dormant_with_vera","wedding_package_followup","trial_followup","competitor_opened","ipl_match_today","local_news_event","weather_heatwave"}

SCOPES={'category':'slug','merchant':'merchant_id','customer':'customer_id','trigger':'id'}

def utcnow(): return datetime.now(timezone.utc).isoformat()
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def fresh(): return {'contexts':{},'sent':{},'semantic':{},'conversations':{},'optouts':{},'recipient_sends':{},'engagement':{},'promo_optouts':{}}

class Engine:
    def __init__(self,db_path=None):
        self.store=StateStore(db_path); self.state=self.store.load() or fresh(); self.state.setdefault('engagement',{}); self.state.setdefault('promo_optouts',{}); self.revision=0; self.session_epoch=0; self.lock=RLock(); self.start=time.monotonic(); self.last_activity=time.monotonic(); self.suppression_reasons={}
    def _idle(self):
        if time.monotonic()-self.last_activity>7200: self.store.clear(); self.state=fresh(); self.suppression_reasons={}; self.revision+=1; self.session_epoch+=1
        self.last_activity=time.monotonic()
    def save(self):
        try: self.store.save(self.state); self.revision+=1
        except (sqlite3.Error,ValueError,TypeError):
            self.state=self.store.load() or fresh(); raise
    def get(self,scope,cid): return self.state['contexts'].get(f'{scope}:{cid}',{}).get('payload')
    def push(self,x):
        if not isinstance(x,dict): return 400,{'accepted':False,'reason':'invalid_context'}
        scope,cid,version,payload=(x.get(k) for k in ('scope','context_id','version','payload'))
        if not isinstance(scope,str) or scope not in SCOPES: return 400,{'accepted':False,'reason':'invalid_scope'}
        if not text(cid) or type(version) is not int or version<1 or not isinstance(payload,dict) or payload.get(SCOPES[scope])!=cid: return 400,{'accepted':False,'reason':'invalid_context'}
        # Top-level identity and JSON validity; unknown fields are preserved for future versions.
        try: json.dumps(payload,allow_nan=False)
        except (ValueError,TypeError): return 400,{'accepted':False,'reason':'invalid_json_value'}
        key=f'{scope}:{cid}'
        with self.lock:
            self._idle(); old=self.state['contexts'].get(key)
            if old and version<old['version']: return 409,{'accepted':False,'reason':'stale_version','current_version':old['version']}
            if not old or version>old['version']:
                self.state['contexts'][key]={'version':version,'payload':payload,'stored_at':utcnow()}; self.save()
            return 200,{'accepted':True,'ack_id':f'ack_{cid}_v{version}','stored_at':self.state['contexts'][key]['stored_at']}
    def recipient(self,mid,uid): return json.dumps([mid,uid],separators=(',',':'))
    def contexts_for(self,t):
        m=self.get('merchant',t.get('merchant_id')); c=self.get('category',m.get('category_slug')) if m else None; u=self.get('customer',t.get('customer_id')) if t.get('scope')=='customer' else None
        if not m or not c or (t.get('scope')=='customer' and not u): raise Suppressed('missing_context')
        return c,m,u
    def tick(self,now,available):
        now=timestamp(now); actions=[]
        with self.lock:
            self._idle(); self.suppression_reasons={}; candidates=[]
            for tid in sorted(set(available)):
                try:
                    t=self.get('trigger',tid)
                    if not t: raise Suppressed('missing_trigger')
                    c,m,u=self.contexts_for(t); mid=m['merchant_id']; uid=u['customer_id'] if u else None; recipient=self.recipient(mid,uid)
                    if self.state['optouts'].get(recipient) or self.state['optouts'].get(self.recipient(mid,None)): raise Suppressed('recipient_optout')
                    if kind(t) in PROMO_KINDS and (self.state['promo_optouts'].get(recipient) or self.state['promo_optouts'].get(self.recipient(mid,None))): raise Suppressed('promotional_optout')
                    if tid in self.state['sent']: raise Suppressed('trigger_already_sent')
                    msg,plan=compose_with_plan(c,m,t,u,now)
                    sk=digest(recipient+'|'+msg['suppression_key']); sem=digest(recipient+'|'+str(kind(t))+'|'+plan.hook.casefold()); exact=digest(recipient+'|'+msg['body'].casefold())
                    if sk in self.state['semantic'] or sem in self.state['semantic'] or exact in self.state['semantic']: raise Suppressed('duplicate_message_or_event')
                    urgency=t.get('urgency',1); urgency=max(1,min(5,urgency)) if num(urgency) else 1
                    # Recent frequency, novelty and time-sensitive intent influence the ranking.
                    prev=self.state['recipient_sends'].get(recipient,[]); recent=[timestamp(x) for x in prev if timestamp(x)>now-timedelta(hours=1)]
                    if recent and max(recent)>now: raise Suppressed('out_of_order_tick')
                    if u and prev and max(timestamp(x) for x in prev)>now-timedelta(hours=24): raise Suppressed('customer_frequency_cap')
                    if len(recent)>=3 or (recent and now-max(recent)<timedelta(minutes=10) and urgency<5): raise Suppressed('merchant_frequency_cap')
                    feedback=self.state.get('engagement',{}).get(recipient,{}).get(str(kind(t)),{}); rejected_at=feedback.get('last_negative_at')
                    if rejected_at and now-timestamp(rejected_at)<timedelta(hours=24) and kind(t) not in {'appointment_tomorrow','supply_alert'}: raise Suppressed('recent_topic_rejection')
                    score=min(3,feedback.get('accept',0))-min(6,2*feedback.get('negative',0))+urgency*10+ (8 if kind(t) in {'active_planning_intent','appointment_tomorrow','supply_alert'} else 0) + (3 if not t['payload'].get('placeholder') else 0) - 4*len(recent)
                    # Prefer evidence-rich / directly requested work to generic reminders.
                    candidates.append((score,tid,t,msg,plan,recipient,mid,uid,sk,sem,exact))
                except Suppressed as e: self.suppression_reasons[tid]=str(e)
                except (ValueError,KeyError,TypeError,AttributeError,OverflowError): self.suppression_reasons[tid]='malformed_evidence'
            recipients=set()
            for _,tid,t,msg,plan,recipient,mid,uid,sk,sem,exact in sorted(candidates,key=lambda v:(-v[0],v[1])):
                if len(actions)>=20: self.suppression_reasons[tid]='tick_action_cap'; continue
                if recipient in recipients: self.suppression_reasons[tid]='recipient_priority_deferred'; continue
                if any(k in self.state['semantic'] for k in (sk,sem,exact)): self.suppression_reasons[tid]='duplicate_message_or_event'; continue
                cid='conv_'+uuid.uuid4().hex; body=msg['body']; # Simulated template, no actual Meta approval.
                from templates import template_for
                template_name,params=template_for(msg,plan)
                action=dict(msg,conversation_id=cid,merchant_id=mid,customer_id=uid,trigger_id=tid,template_name=template_name,template_params=params); actions.append(action)
                self.state['sent'][tid]=cid
                for key in (sk,sem,exact): self.state['semantic'][key]=tid
                self.state['recipient_sends'].setdefault(recipient,[]).append(now.isoformat()); recipients.add(recipient)
                self.state['conversations'][cid]={'merchant_id':mid,'customer_id':uid,'trigger_id':tid,'created_at':now.isoformat(),'last_at':now.isoformat(),'last_turn':0,'closed':False,'history':[],'responses':{},'auto_count':0,'delivered':False,'last_body':body,'intent':None,'pending':plan.promise}
            if actions: self.save()
        return {'actions':actions}
    def context_fingerprint(self,c,m,t,u):
        return digest(json.dumps([c,m,t,u],sort_keys=True,ensure_ascii=False))
    def reply(self,x,informational_intent=None,semantic_topic=None):
        if not isinstance(x,dict): raise ValueError('invalid reply')
        turn=x.get('turn_number'); message=x.get('message'); now=timestamp(x.get('received_at')); cid=x.get('conversation_id');
        if type(turn) is not int or turn<1 or not isinstance(message,str) or len(message)>10000 or not text(cid): raise ValueError('invalid reply fields')
        end=lambda why:{'action':'end','rationale':why}
        with self.lock:
            self._idle(); conv=self.state['conversations'].get(cid)
            if not conv or conv['merchant_id']!=x.get('merchant_id') or conv['customer_id']!=x.get('customer_id') or x.get('from_role')!=('customer' if conv['customer_id'] else 'merchant'): return end('Unknown or mismatched conversation.')
            recipient=self.recipient(conv['merchant_id'],conv['customer_id']); key=str(turn); intent=classify(message,conv['history']); last=timestamp(conv['last_at'])
            # A revoked recipient or new opt-out must never receive a cached send.
            if intent=='promo_optout':
                self.state['promo_optouts'][recipient]=True; conv['closed']=True; self.save(); return end('Promotional opt-out recorded; promotional outreach disabled.')
            if intent=='optout':
                self.state['optouts'][recipient]=True; conv['closed']=True; self.save(); return end('Opt-out recorded; future proactive outreach disabled for this recipient.')
            if self.state['optouts'].get(recipient) or self.state['optouts'].get(self.recipient(conv['merchant_id'],None)): return end('Recipient opted out.')
            try:
                t=self.get('trigger',conv['trigger_id']); c,m,u=self.contexts_for(t)
                if m['merchant_id']!=conv['merchant_id'] or (u['customer_id'] if u else None)!=conv['customer_id']: raise Suppressed('identity changed')
                if m.get('opted_out') or m.get('marketing_opt_out'): raise Suppressed('merchant opted out')
                if kind(t) in PROMO_KINDS and (self.state['promo_optouts'].get(recipient) or self.state['promo_optouts'].get(self.recipient(conv['merchant_id'],None))): raise Suppressed('promotional optout')
                if u: eligible_customer(m,t,u,now)
            except (Suppressed,ValueError,KeyError,TypeError,AttributeError):
                conv['closed']=True; self.save(); return end('Latest context no longer permits this conversation.')
            if key in conv['responses']:
                if timestamp(t['expires_at'])<=now: return end('Original trigger expired; cached send is no longer valid.')
                old=conv['responses'][key]
                if old['message_hash']!=digest(message): return end('Conflicting repeated turn.')
                if old.get('context_fingerprint')!=self.context_fingerprint(c,m,t,u): return end('Context changed since this turn; please send a new turn.')
                return old['result']
            if conv['closed'] or turn<=conv['last_turn'] or now<last: return end('Conversation closed or stale turn.')
            if intent in {'uncertain','objection'} and informational_intent in {'question','objection','price','uncertain'}: intent=informational_intent
            # Genuine inbound opens a new free-form window; stale triggers still fail plan validation.
            if intent not in {'auto'}: conv['last_inbound_at']=now.isoformat()
            conv['intent']=intent; feedback=self.state.setdefault('engagement',{}).setdefault(recipient,{}).setdefault(str(kind(t)),{}); feedback[intent]=feedback.get(intent,0)+1; conv['history'].append(message); conv['history']=conv['history'][-12:]; conv['last_turn']=turn; conv['last_at']=now.isoformat()
            if intent in {'negative','thanks'}:
                if intent=='negative': feedback['last_negative_at']=now.isoformat()
                result=end('Recipient declined or finished; no further nudges.'); conv['closed']=True
            elif intent=='auto':
                conv['auto_count']+=1
                if conv['auto_count']>=2: result=end('Repeated automated response; ending without further messaging.'); conv['closed']=True
                else: result={'action':'wait','wait_seconds':14400,'rationale':'Likely business auto-reply; no competing outbound message.'}
            elif intent=='busy': result={'action':'wait','wait_seconds':min(86400,86400 if re.search(r'\b(kal|tomorrow)\b|कल',message,re.I) else 1800),'rationale':'Recipient requested postponement; no unsolicited nudge scheduled.'}
            elif intent=='hostile' and feedback.get('hostile',0)>1: result=end('Repeated hostility; ending respectfully.'); conv['closed']=True
            else:
                try: plan=build_plan(c,m,t,u,now); result=response_for(intent,message,plan,c,m,t,u,conv,semantic_topic)
                except (Suppressed,ValueError,TypeError,KeyError,AttributeError,OverflowError): result=end('Original action is no longer supported by current evidence.'); conv['closed']=True
            if result['action']=='send':
                if result['body']==conv['last_body']: result=end('Avoid repeated reply.'); conv['closed']=True
                else: conv['last_body']=result['body']
            if result['action']=='end': conv['closed']=True
            conv['responses'][key]={'message_hash':digest(message),'result':result,'context_fingerprint':self.context_fingerprint(c,m,t,u)}; self.save(); return result
    def teardown(self):
        with self.lock: self.store.clear(); self.state=fresh(); self.suppression_reasons={}; self.revision+=1; self.session_epoch+=1; return {'status':'ok','cleared':True}
    def health(self):
        with self.lock:
            self._idle(); return {'status':'ok','uptime_seconds':int(time.monotonic()-self.start),'contexts_loaded':{s:sum(k.startswith(s+':') for k in self.state['contexts']) for s in SCOPES}}

    def preview(self):
        with self.lock:
            self._idle(); draft=object.__new__(Engine); draft.state=copy.deepcopy(self.state); draft.lock=RLock(); draft.revision=self.revision;draft.session_epoch=self.session_epoch; draft.last_activity=time.monotonic();draft.start=self.start;draft.suppression_reasons={};draft.save=lambda:None
            return self.revision,draft
    def commit_preview(self,revision,draft):
        with self.lock:
            if self.revision!=revision:return False
            self.state=draft.state;self.suppression_reasons=draft.suppression_reasons;self.save();return True

async def hybrid_tick(e,runtime,now,available):
    if not runtime.config.enabled:return await run_in_threadpool(e.tick,now,available)
    revision,draft=await run_in_threadpool(e.preview)
    result=await run_in_threadpool(draft.tick,now,available)
    if not result['actions']:
        # Recheck against current state instead of committing a no-op snapshot.
        return await run_in_threadpool(e.tick,now,available)
    async def improve(a):
        if a['customer_id'] is not None:return
        t=draft.get('trigger',a['trigger_id']);c,m,u=draft.contexts_for(t)
        plan=build_plan(c,m,t,u,timestamp(now));body=await proactive(runtime,c,m,t,a,plan,draft.context_fingerprint(c,m,t,u))
        if body:
            recipient=draft.recipient(a['merchant_id'],None);exact=digest(recipient+'|'+body.casefold())
            if exact in draft.state['semantic']:return
            draft.state['semantic'][exact]=a['trigger_id'];a['body']=body;a['template_name'],a['template_params']=template_for(a,plan);draft.state['conversations'][a['conversation_id']]['last_body']=body;runtime.count('hybrid_messages')
    tasks=[asyncio.create_task(improve(a)) for a in result['actions']]
    try:
        async with asyncio.timeout(runtime.config.deadline):await asyncio.gather(*tasks,return_exceptions=True)
    except TimeoutError:runtime.count('endpoint_deadline_fallback')
    if await run_in_threadpool(e.commit_preview,revision,draft):return result
    runtime.count('revision_conflicts')
    if e.session_epoch!=draft.session_epoch:return {'actions':[]}
    return await run_in_threadpool(e.tick,now,available)

async def hybrid_reply(e,runtime,x):
    if not runtime.config.enabled or not isinstance(x,dict):return await run_in_threadpool(e.reply,x)
    revision,draft=await run_in_threadpool(e.preview)
    # Run the full policy gate on the snapshot first. Do not send data for failed or cached turns.
    cid=x.get('conversation_id');conv=draft.state['conversations'].get(cid) if isinstance(cid,str) else None
    before=copy.deepcopy(conv) if conv else None
    result=await run_in_threadpool(draft.reply,x)
    if before and before['customer_id'] is None and result.get('action')=='send' and str(x.get('turn_number')) not in before['responses']:
        t=draft.get('trigger',before['trigger_id']);c,m,u=draft.contexts_for(t)
        plan=build_plan(c,m,t,u,timestamp(x['received_at']))
        try:
            async with asyncio.timeout(runtime.config.deadline):decision=await reply_plan(runtime,c,m,t,before,x['message'],plan,draft.context_fingerprint(c,m,t,u))
        except TimeoutError:decision=None;runtime.count('endpoint_deadline_fallback')
        if decision:
            intent,bridge,topic=decision
            # Re-run deterministic reply with model's safe informational intent only.
            if intent!=classify(x['message'],before['history']) or topic not in {None,'general'}:
                rev2,alternative=await run_in_threadpool(e.preview)
                if rev2==revision:
                    alternative_result=await run_in_threadpool(alternative.reply,x,intent,topic)
                    if alternative_result.get('action')=='send':draft,result=alternative,alternative_result
            if bridge and not result['body'].startswith(bridge) and not taboo(c,bridge+' '+result['body']):
                result['body']=bridge+' '+result['body']
            current=draft.state['conversations'][cid]
            if result['body']!=before['last_body']:
                current['last_body']=result['body'];current['responses'][str(x['turn_number'])]['result']=result;runtime.count('hybrid_replies')
    if await run_in_threadpool(e.commit_preview,revision,draft):return result
    runtime.count('revision_conflicts')
    if e.session_epoch!=draft.session_epoch:return {'action':'end','rationale':'Test session was cleared.'}
    return await run_in_threadpool(e.reply,x)

engine=Engine(os.getenv('VERA_STATE_DB') or None)
runtime=Runtime()
app=FastAPI(title='Vera hybrid merchant assistant',version='4.0.0')
@app.post('/v1/context')
async def context(request:Request):
    try:
        raw=await request.body()
        if len(raw)>500*1024: return JSONResponse({'accepted':False,'reason':'payload_too_large'},status_code=400)
        code,data=await run_in_threadpool(engine.push,json.loads(raw))
    except (ValueError,TypeError,AttributeError): code,data=400,{'accepted':False,'reason':'invalid_context'}
    except sqlite3.Error: code,data=503,{'accepted':False,'reason':'state_unavailable'}
    return JSONResponse(data,status_code=code)
@app.post('/v1/tick')
async def tick(request:Request):
    try:
        x=await request.json()
        if not isinstance(x,dict) or not isinstance(x.get('available_triggers'),list) or not all(isinstance(i,str) for i in x['available_triggers']): raise ValueError()
        return await hybrid_tick(engine,runtime,x['now'],x['available_triggers'])
    except (ValueError,KeyError,TypeError,AttributeError): return JSONResponse({'actions':[]},status_code=400)
    except sqlite3.Error: return JSONResponse({'actions':[]},status_code=503)
@app.post('/v1/reply')
async def reply(request:Request):
    try: return await hybrid_reply(engine,runtime,await request.json())
    except (ValueError,TypeError,KeyError,AttributeError): return JSONResponse({'action':'end','rationale':'Malformed reply.'},status_code=400)
    except sqlite3.Error: return JSONResponse({'action':'end','rationale':'State unavailable.'},status_code=503)
@app.get('/v1/healthz')
def health(): return engine.health()
@app.get('/v1/metadata')
def metadata():
    return {'team_name':os.getenv('TEAM_NAME',''),'team_members':[x.strip() for x in os.getenv('TEAM_MEMBERS','').split(',') if x.strip()],'model':(runtime.config.provider+'/'+runtime.config.model+' (guarded hybrid)' if runtime.config.enabled else 'deterministic evidence and intent engine'),'approach':'Context-grounded trigger routing, ranked outreach, scoped consent, multi-turn action handoff and transactional state','contact_email':os.getenv('CONTACT_EMAIL',''),'version':'4.0.0','submitted_at':os.getenv('SUBMITTED_AT')}
@app.post('/v1/teardown')
def teardown():
    result=engine.teardown();runtime.clear();return result
