"""Constrained semantic plans. All factual strings stay under application control.
The model chooses ordering, engagement framing and informational intent; it cannot
write arbitrary facts or tool arguments. Merchant-only model routing by design.
"""
import re, asyncio
from composer import build_plan,lang,kind,taboo,article,obj,text
from intent import classify
from templates import template_for
STRATEGIES={'practical','curiosity','recognition','evidence','effort'}
BRIDGES={'en':{'none':'','attention':'Something caught my attention.','practical':'Here is a useful place to start.','review':'Worth a closer look.'},'mix':{'none':'','attention':'Ek baat dhyan mein aayi.','practical':'Isse shuruaat kar sakte hain.','review':'Is par ek baar nazar daal sakte hain.'},'hi':{'none':'','attention':'एक बात ध्यान में आई।','practical':'इससे शुरुआत कर सकते हैं।','review':'इस पर एक बार ध्यान देना उपयोगी होगा।'}}
REPLY_BRIDGES={'en':{'none':'','ack':'I understand.','practical':'Here is what we can check.'},'mix':{'none':'','ack':'Samajh gaya.','practical':'Isse shuruaat kar sakte hain.'},'hi':{'none':'','ack':'समझ गया।','practical':'इससे शुरुआत कर सकते हैं।'}}

def redact(s,m):
    s=str(s); i=obj(m.get('identity'))
    for v in sorted({text(i.get(k)) for k in ('name','owner_first_name','owner_name','phone','email','locality','city','address')}-{''},key=len,reverse=True):
        s=re.sub(re.escape(v),'[business detail]',s,flags=re.I)
    s=re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?:\+91[- ]?)?\b[6-9]\d{9}\b|https?://\S+','[redacted]',s)
    return s[:1600]

def valid_proactive(v,ids,bridges,ctas):
    return (isinstance(v,dict) and set(v) in ({'strategy','order','bridge','cta'},{'strategy','order','bridge','cta','surface'}) and isinstance(v['strategy'],str) and v['strategy'] in STRATEGIES and isinstance(v['order'],list) and all(isinstance(x,str) for x in v['order']) and sorted(v['order'])==sorted(ids) and isinstance(v['bridge'],str) and v['bridge'] in bridges and isinstance(v['cta'],str) and v['cta'] in ctas and ('surface' not in v or surface_valid(v['surface'],v['order'],v['bridge'])))

def surface_valid(surface,order,bridge):
    # Model may author line breaks and place a safe bridge, but every fact and CTA is an immutable slot.
    if not isinstance(surface,str) or len(surface)>220 or not re.fullmatch(r'[a-z\[\] \n]+',surface) or '\n\n\n' in surface:return False
    parts=surface.split();expected=['[greeting]']+['['+k+']' for k in order]+['[cta]']
    if bridge!='none':
        if parts.count('[bridge]')!=1:return False
        index=parts.index('[bridge]')
        if not 1<=index<len(parts)-1:return False
        parts.remove('[bridge]')
    return parts==expected

TOPICS={"general","budget","hours","evidence","steps","cause","clarify"}

def valid_reply(v,bridges,topics=TOPICS):
    return (isinstance(v,dict) and set(v) in ({'intent','strategy','bridge'},{'intent','strategy','bridge','topic'}) and isinstance(v['intent'],str) and v['intent'] in {'question','objection','price','uncertain'} and isinstance(v['strategy'],str) and v['strategy'] in STRATEGIES and isinstance(v['bridge'],str) and v['bridge'] in bridges and ('topic' not in v or (isinstance(v['topic'],str) and v['topic'] in topics)))

def plan_data(c,m,t,plan,base):
    l=lang(m); b=BRIDGES[l]; voice=obj(c.get('voice')); facts={'hook':plan.hook.strip()}
    if plan.value.strip():facts['value']=plan.value.strip()
    if l=='en' and plan.mode=='binary_yes_no':
        ctas={'share':f'Shall I share {article(plan.promise)}?','prepare':f'I can prepare {article(plan.promise)} for you. Interested?','help':f'Would {article(plan.promise)} be useful?'}
    else:ctas={'preserve':'Keep the existing question exactly'}
    data={'category':c['slug'],'tone':str(voice.get('tone',''))[:100],'trigger':str(kind(t)),'language':l,'facts':{k:redact(v,m) for k,v in facts.items()},'objective':redact(plan.promise,m),'bridges':b,'ctas':{k:redact(v,m) for k,v in ctas.items()},'existing':redact(base,m),'has_prior_engagement':bool(m.get('conversation_history'))}
    return data,facts,ctas,l

async def proactive(runtime,c,m,t,base,plan,scope=""):
    try:
        data,facts,ctas,l=plan_data(c,m,t,plan,base['body']); bridges=BRIDGES[l]
        # Localized messages preserve existing fully localized factual text; do not translate via unverified model.
        v=await runtime.ask('proactive',data,lambda x:valid_proactive(x,facts,bridges,ctas),scope)
        if not v:return None
        bridge=bridges[v['bridge']]
        if l=='en' and plan.mode=='binary_yes_no':
            # Keep greeting exactly as grounded in the deterministic message.
            start=min((base['body'].find(x) for x in facts.values() if x in base['body']),default=-1)
            if start<0:return None
            greeting=base['body'][:start].strip()
            body=' '.join(x for x in [greeting,bridge,*[facts[k] for k in v['order']],ctas[v['cta']]] if x)
            if 'surface' in v:
                slots={'greeting':greeting,'bridge':bridge,'cta':ctas[v['cta']],**facts};body=re.sub(r'\[([a-z]+)\]',lambda match:slots[match[1]],v['surface']).strip()
        else:
            body=base['body']
            if bridge:
                # Preserve original localized facts, greeting and CTA.
                end=body.find(', ')
                body=body[:end+1]+' '+bridge+' '+body[end+2:] if end>=0 else bridge+' '+body
        if len(body)>max(1000,len(base['body'])+120) or taboo(c,body):return None
        if body==base['body']:return None
        if any(str(h.get('body','')).casefold()==body.casefold() for h in m.get('conversation_history',[]) if isinstance(h,dict)):return None
        return body
    except (ValueError,KeyError,TypeError,AttributeError):return None

async def reply_plan(runtime,c,m,t,conv,message,plan,scope=""):
    intent=classify(message,conv['history']);l=lang(m,latest=message)
    if intent not in {'question','objection','uncertain','price'}:return None
    # Never send raw customer messages to providers. Caller enforces merchant-only.
    topics={'general','budget','hours','steps','clarify'}
    if kind(t) in {'perf_dip','perf_spike','seasonal_perf_dip'}:topics.add('cause')
    if kind(t) in {'research_digest','regulation_change','cde_opportunity','supply_alert','category_seasonal','category_trend_movement'}:topics.add('evidence')
    data={'topics':sorted(topics),'category':c['slug'],'trigger':str(kind(t)),'language':l,'deterministic_intent':intent,'reply':redact(message,m),'last_outbound':redact(conv['last_body'],m),'recent_replies':[redact(x,m) for x in conv['history'][-4:]],'evidence':{'hook':redact(plan.hook,m),'value':redact(plan.value,m),'deliverable':redact(plan.promise,m),'price':plan.price},'bridges':REPLY_BRIDGES[l]}
    v=await runtime.ask('reply',data,lambda x:valid_reply(x,REPLY_BRIDGES[l],topics),scope)
    if not v:return None
    # Preserve explicit pricing and any already-classified question. Ambiguous replies may be upgraded only to informational intent.
    chosen=intent if intent in {'price','question'} else v['intent']
    return chosen,REPLY_BRIDGES[l][v['bridge']],(v.get('topic') if chosen!='price' else None)
