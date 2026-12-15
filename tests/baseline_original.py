"""Deterministic merchant-facing performance-dip vertical slice."""
from datetime import datetime, timezone
import math
import os
import re
import time
from threading import RLock
from typing import Any
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

METRICS = {'calls':'profile calls', 'views':'profile views', 'directions':'direction requests', 'ctr':'click-through rate'}
CHECKS = {
    'dentists': ('patient enquiry', 'clinic hours and contact details', 'treatment and appointment information'),
    'salons': ('salon booking', 'salon hours and contact details', 'service menu and booking information'),
    'restaurants': ('restaurant enquiry', 'opening hours and contact details', 'menu and ordering information'),
    'gyms': ('membership enquiry', 'gym hours and contact details', 'membership and trial-session information'),
    'pharmacies': ('pharmacy enquiry', 'pharmacy hours and contact details', 'store services and contact information'),
}

class Suppressed(ValueError):
    """No supported, grounded message can be composed."""

def num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)

def require(ok, reason):
    if not ok: raise Suppressed(reason)

def pct(x):
    return f'{100*x:.2f}'.rstrip('0').rstrip('.') + '%'

def count(x):
    return f'{x:,.2f}'.rstrip('0').rstrip('.') if x % 1 else f'{x:,.0f}'

def audit(merchant, category):
    identity = merchant.get('identity') or {}
    label, first, second = CHECKS[category['slug']]
    if identity.get('verified') is False:
        first = 'complete Google Business Profile verification, then confirm ' + first
    return label, first, second

def _compose(category: dict, merchant: dict, trigger: dict, customer: dict | None = None):
    """Challenge composer contract. Raises Suppressed when no send is justified.
    Expiry is enforced by tick, which has the judge's simulated clock.
    """
    require(trigger.get('kind') == 'perf_dip', 'unsupported_trigger')
    require(trigger.get('scope') == 'merchant' and trigger.get('customer_id') is None and customer is None, 'unsupported_scope')
    require(bool(merchant.get('merchant_id')) and trigger.get('merchant_id') == merchant.get('merchant_id'), 'merchant_mismatch')
    slug = category.get('slug')
    require(slug in CHECKS and merchant.get('category_slug') == slug, 'category_mismatch')
    p = trigger.get('payload') or {}
    require(isinstance(p, dict), 'invalid_payload')
    require(not p.get('category') or p['category'] == slug, 'trigger_category_mismatch')
    perf = merchant.get('performance') or {}
    changes = perf.get('delta_7d') or {}
    metric, delta, window = p.get('metric'), p.get('delta_pct'), p.get('window')
    if p.get('placeholder') is True:
        candidates = [(v, k) for k in METRICS if num(v := changes.get(k+'_pct')) and -1 <= v < 0]
        require(bool(candidates), 'no_observed_decline')
        delta, metric = min(candidates)  # strongest decline; stable alphabetical tie-break
        window = '7d'
        origin = 'merchant.performance.delta_7d (placeholder trigger)'
    else:
        require(metric in METRICS and num(delta) and -1 <= delta < 0, 'invalid_decline')
        require(isinstance(window, str) and re.fullmatch(r'[1-9][0-9]{0,2}d', window), 'invalid_window')
        latest = changes.get(metric+'_pct')
        if window == '7d' and num(latest):
            require(math.isclose(latest, delta, abs_tol=0.0001), 'trigger_merchant_conflict')
        origin = 'trigger.payload'
    require(isinstance(trigger.get('suppression_key'), str) and bool(trigger['suppression_key'].strip()), 'missing_suppression_key')
    identity = merchant.get('identity') or {}
    name = identity.get('name')
    require(isinstance(name, str) and bool(name.strip()), 'missing_business_name')
    owner = identity.get('owner_first_name')
    voice = category.get('voice') or {}
    greeting = ('Dr. '+owner if slug == 'dentists' and voice.get('tone') == 'peer_clinical' else 'Hi '+owner) if isinstance(owner, str) and owner.strip() else name+' team'
    language = identity.get('language_pref') or merchant.get('language_pref') or ''
    langs = identity.get('languages') or []
    mix = ('hi' in str(language).lower() and 'en' in str(language).lower()) or (not language and 'hi' in langs and 'en' not in langs)
    label, first, second = audit(merchant, category)
    period = window[:-1] + ' days'
    current = perf.get(metric)
    peer = (category.get('peer_stats') or {}).get('avg_ctr' if metric == 'ctr' else 'avg_'+metric+'_30d')
    fmt = pct if metric == 'ctr' else count
    # Compare only same-window data; never treat a category average as a local or weekly baseline.
    comparison = ''
    if perf.get('window_days') == 30 and num(current) and current >= 0:
        comparison = f' Your 30-day {METRICS[metric]}: {fmt(current)}'
        if num(peer) and peer >= 0:
            comparison += f' vs category average {fmt(peer)}'
        comparison += '.'
    issue = ' Your Google profile is also unverified.' if identity.get('verified') is False else ''
    if mix:
        hook = f'{name} ke {METRICS[metric]} pichhle {period} mein {pct(-delta)} gire hain.'
        cta_text = f'{label} checklist ke liye YES reply karein; skip karne ke liye STOP.'
    else:
        hook = f'{name}’s {METRICS[metric]} fell {pct(-delta)} over the last {period}.'
        cta_text = f'Reply YES for a short {label} checklist, or STOP to skip.'
    body = f'{greeting}, {hook}{comparison}{issue} {cta_text}'
    taboos = voice.get('vocab_taboo', voice.get('taboos', [])) or []
    require(not any(isinstance(x,str) and x and x.casefold() in body.casefold() for x in taboos), 'category_voice_violation')
    require(not any(h.get('from') == 'vera' and h.get('body') == body for h in (merchant.get('conversation_history') or [])), 'already_in_history')
    return {'body': body, 'cta':'binary_yes_no', 'send_as':'vera', 'suppression_key':trigger['suppression_key'],
            'rationale':f'perf_dip from {origin}; {slug} category voice and same-window benchmarks where available; merchant-specific {metric}; offers an audit without asserting causality.'}, [greeting, hook, comparison, issue, cta_text]

def compose(category: dict, merchant: dict, trigger: dict, customer: dict | None = None) -> dict:
    return _compose(category, merchant, trigger, customer)[0]

def timestamp(s):
    t = datetime.fromisoformat(s.replace('Z', '+00:00'))
    if t.tzinfo is None: raise ValueError('timezone required')
    return t

def utcnow(): return datetime.now(timezone.utc).isoformat()

class Engine:
    def __init__(self):
        self.contexts = {}
        self.sent = set()
        self.conversations = {}
        self.optouts = set()
        self.lock = RLock()
        self.start = time.monotonic()

    def get(self, scope, id):
        return self.contexts.get((scope, id), {}).get('payload')

    def push(self, x):
        scope, id, version, payload = (x.get(k) for k in ('scope','context_id','version','payload'))
        keys = {'category':'slug','merchant':'merchant_id','trigger':'id','customer':'customer_id'}
        if scope not in keys: return 400, {'accepted':False,'reason':'invalid_scope'}
        if not isinstance(id,str) or not id or type(version) is not int or version < 1 or not isinstance(payload,dict) or payload.get(keys[scope]) != id:
            return 400, {'accepted':False,'reason':'invalid_context'}
        key = (scope,id)
        with self.lock:
            old = self.contexts.get(key)
            if old and version < old['version']:
                return 409, {'accepted':False,'reason':'stale_version','current_version':old['version']}
            if not old or version > old['version']:
                self.contexts[key] = {'version':version,'payload':payload,'stored_at':utcnow()}
            return 200, {'accepted':True,'ack_id':f'ack_{id}_v{version}','stored_at':self.contexts[key]['stored_at']}

    def tick(self, now, available):
        now = timestamp(now)
        actions = []
        with self.lock:
            triggers = [self.get('trigger',i) for i in sorted(set(available))]
            def order(t):
                priority=t.get('urgency',0)
                return (-priority if num(priority) else 0, t['id'])
            active = sorted((t for t in triggers if t), key=order)
            for t in active:
                if len(actions) >= 20: break
                try:
                    if timestamp(t['expires_at']) <= now: continue
                    mid = t['merchant_id']
                    if mid in self.optouts: continue
                    if any(c['merchant_id']==mid and not c['closed'] for c in self.conversations.values()): continue
                    m = self.get('merchant',mid)
                    if not m: continue
                    c = self.get('category',m.get('category_slug'))
                    if not c: continue
                    msg, params = _compose(c,m,t)
                    key = (mid,msg['suppression_key'])
                    if key in self.sent or any(a['merchant_id']==mid for a in actions): continue
                    cid = 'conv_'+t['id']
                    if cid in self.conversations: continue
                    # Simulated template: {{1}}, {{2}}{{3}}{{4}} {{5}}. No real Meta approval implied.
                    action = dict(msg, conversation_id=cid,merchant_id=mid,customer_id=None,trigger_id=t['id'],template_name='vera_perf_dip_v1',template_params=params)
                    self.sent.add(key)
                    self.conversations[cid] = {'merchant_id':mid,'closed':False,'last_turn':0,'responses':{},'slug':c['slug']}
                    actions.append(action)
                except (Suppressed, KeyError, ValueError, TypeError, AttributeError):
                    continue
        return {'actions':actions}

    def reply(self,x):
        with self.lock:
            c = self.conversations.get(x.get('conversation_id'))
            if not c or x.get('merchant_id')!=c['merchant_id'] or x.get('from_role')!='merchant' or x.get('customer_id') is not None:
                return {'action':'end','rationale':'Unknown or mismatched conversation.'}
            turn=x.get('turn_number')
            if turn in c['responses']: return c['responses'][turn]
            if c['closed'] or type(turn) is not int or turn <= c['last_turn']: return {'action':'end','rationale':'Conversation closed or stale turn.'}
            text = str(x.get('message','')).casefold().strip()
            if re.search(r'\b(stop|unsubscribe|not interested|no thanks|do not message|don.t message|mat bhej)\b',text) or text in {'no','nahi','nahin'}:
                if re.search(r'\b(stop|unsubscribe|do not message|don.t message|mat bhej)\b',text): self.optouts.add(c['merchant_id'])
                result={'action':'end','rationale':'Merchant declined; no further nudges.'}; c['closed']=True
            elif re.search(r'thank you for (contacting|reaching)|auto.?reply|we (will|shall) get back',text):
                result={'action':'wait','wait_seconds':14400,'rationale':'Likely automated reply; back off.'}
            elif re.search(r'\b(later|busy|tomorrow|baad)\b',text):
                result={'action':'wait','wait_seconds':1800,'rationale':'Merchant requested time.'}
            elif re.search(r'\b(yes|sure|send|okay|ok|haan|han|go ahead|please share)\b',text):
                m=self.get('merchant',c['merchant_id']); cat=self.get('category',c['slug'])
                if not m or not cat or m.get('category_slug')!=c['slug']:
                    result={'action':'end','rationale':'Context changed; audit not safe to deliver.'}
                else:
                    _,first,second=audit(m,cat)
                    result={'action':'send','body':f'Here’s the checklist: 1) {first[0].upper()+first[1:]}. 2) Review {second}. 3) Compare the next 7 days of profile performance with the previous 7 days. These are checks, not a confirmed cause of the decline.','cta':'none','rationale':'Delivered the requested checklist immediately; no changes made to the merchant profile.'}
                c['closed']=True
            else:
                result={'action':'end','rationale':'Reply outside this narrow flow; no unsupported promise or repeat pitch.'}; c['closed']=True
            c['last_turn']=turn; c['responses'][turn]=result
            return result

engine=Engine()
app=FastAPI(title='Vera deterministic first flow')

@app.post('/v1/context')
async def context(request:Request):
    raw=await request.body()
    if len(raw)>500*1024: return JSONResponse({'accepted':False,'reason':'payload_too_large'},status_code=400)
    try: x=await request.json(); code,data=engine.push(x)
    except (ValueError,TypeError,AttributeError): code,data=400,{'accepted':False,'reason':'invalid_context'}
    return JSONResponse(data,status_code=code)

@app.post('/v1/tick')
async def tick(request:Request):
    try:
        x=await request.json()
        if not isinstance(x.get('available_triggers'),list) or not all(isinstance(i,str) for i in x['available_triggers']): raise ValueError()
        return engine.tick(x['now'],x['available_triggers'])
    except (ValueError,KeyError,TypeError,AttributeError): return JSONResponse({'actions':[]},status_code=400)

@app.post('/v1/reply')
async def reply(request:Request):
    try: return engine.reply(await request.json())
    except (ValueError,TypeError,AttributeError): return JSONResponse({'action':'end','rationale':'Malformed reply'},status_code=400)

@app.get('/v1/healthz')
def health():
    with engine.lock:
        return {'status':'ok','uptime_seconds':int(time.monotonic()-engine.start),'contexts_loaded':{s:sum(k[0]==s for k in engine.contexts) for s in ('category','merchant','customer','trigger')}}

@app.get('/v1/metadata')
def metadata():
    return {'team_name':os.getenv('TEAM_NAME','Vera prototype'),'team_members':[n.strip() for n in os.getenv('TEAM_MEMBERS','').split(',') if n.strip()],'model':'none (deterministic rules)','approach':'Single merchant perf_dip flow','contact_email':os.getenv('CONTACT_EMAIL',''),'version':'0.1.0','submitted_at':os.getenv('SUBMITTED_AT')}
