"""Grounded evidence-to-action composition. No network calls or learned test answers."""
from dataclasses import dataclass
from datetime import datetime, timezone
import math,re,hashlib
from temporal import timing_reason, date_value, digest_timing_reason

class Suppressed(ValueError): pass

def require(ok, reason):
    if not ok: raise Suppressed(reason)
def num(x): return type(x) in (int,float) and math.isfinite(x)
def pct(x): return f'{x*100:.2f}'.rstrip('0').rstrip('.')+'%'
def human(x): return str(x).replace('_',' ')
def article(s):
    if s.endswith('steps'): return s
    return ('an ' if s[:1].lower() in 'aeiou' else 'a ')+s
def timestamp(s):
    require(isinstance(s,str),'invalid_timestamp'); t=datetime.fromisoformat(s.replace('Z','+00:00'));  require(t.tzinfo is not None,'missing_timezone'); return t

def obj(x): return x if isinstance(x,dict) else {}
def items(x): return [i for i in x if isinstance(i,dict)] if isinstance(x,list) else []
def text(x): return x.strip() if isinstance(x,str) else ''
def active_offer(m,now=None):
    for o in items(m.get('offers')):
        if o.get('status')!='active' or not text(o.get('title')): continue
        if now:
            from temporal import IST
            today=now.astimezone(IST).date(); start=o.get('started') or o.get('starts_at'); end=o.get('expires_at') or o.get('ends_at') or o.get('expiry_date') or o.get('expires')
            if start and (date_value(start) is None or date_value(start)>today): continue
            if end and (date_value(end) is None or date_value(end)<today): continue
            if text(o.get('expires_at')) and 'T' in o['expires_at']:
                try:
                    if timestamp(o['expires_at'])<=now: continue
                except (ValueError,TypeError,AttributeError): continue
        return o['title']
    return '' 
CHECKS={
'dentists':('patient enquiries','clinic hours and contact details','treatment and appointment information','recall and appointment outreach'),
'salons':('salon bookings','salon hours and booking links','service menu and stylist availability','repeat-service bookings'),
'restaurants':('orders and table enquiries','opening hours and ordering links','menu, photos and delivery information','meal-time orders'),
'gyms':('membership enquiries','class timetable and enquiry links','trial-session and membership details','trial conversion and renewals'),
'pharmacies':('pharmacy enquiries','store hours and contact details','verified store services and delivery details','consented refill and service reminders')}
METRICS={'calls':'profile calls','views':'profile views','directions':'direction requests','ctr':'click-through rate','leads':'leads'}
ALIASES={'category_research_digest_release':'research_digest','research_digest_release':'research_digest','scheduled_recurring':'curious_ask_due','weather_heatwave':'weather_heatwave','heatwave':'weather_heatwave','festival':'festival_upcoming','news':'local_news_event','local_news':'local_news_event','monsoon':'local_news_event','fuel':'local_news_event','ipl':'ipl_match_today'}
CUSTOMER_SCOPES={'recall_due':{'recall_reminders'},'appointment_tomorrow':{'appointment_reminders'},'customer_lapsed_soft':{'winback_offers','promotional_offers'},'customer_lapsed_hard':{'winback_offers','promotional_offers'},'trial_followup':{'trial_followup','program_updates','kids_program_updates'},'chronic_refill_due':{'refill_reminders'},'wedding_package_followup':{'bridal_package_followup'},'unplanned_slot_open':{'appointment_reminders','slot_notifications'},'renewal_due':{'renewal_reminders'}}
KINDS=set(CUSTOMER_SCOPES)|{'perf_dip','perf_spike','seasonal_perf_dip','research_digest','regulation_change','cde_opportunity','supply_alert','category_seasonal','category_trend_movement','competitor_opened','review_theme_emerged','milestone_reached','festival_upcoming','ipl_match_today','weather_heatwave','local_news_event','active_planning_intent','curious_ask_due','dormant_with_vera','gbp_unverified','winback_eligible'}|set(ALIASES)

def kind(t): return ALIASES.get(t.get('kind'),t.get('kind'))
def lang(m,u=None,latest=''):
    if latest:
        if re.search(r'\b(in english|english please|english mein)\b',latest,re.I): return 'en'
        if re.search(r'\b(hinglish|roman hindi)\b',latest,re.I): return 'mix'
        if re.search(r'\b(in hindi|hindi mein|hindi please)\b',latest,re.I): return 'hi'
        if re.search('[\u0900-\u097f]',latest): return 'hi'
        if re.search(r'\b(haan|han|bhej|bhai|kya|kaise|nahi|chahiye|abhi|karna|karo|batao|theek|acha|kitna|kitne|kal|bata|padega|bhejna|chahiye|mat|nhi)\b',latest,re.I): return 'mix'
        if re.search(r'[a-zA-Z]{3}',latest): return 'en'
    i=obj((u or m).get('identity')); v=str(i.get('language_pref') or (u or m).get('language_pref') or '').lower()
    if 'mix' in v or 'hinglish' in v or ('hi' in v and 'en' in v): return 'mix'
    if v in ('hi','hindi','hi-in') or (not v and i.get('languages')==['hi']): return 'hi'
    if not v and not u:
        for h in reversed(items(m.get('conversation_history'))):
            if h.get('from')=='merchant' and text(h.get('body')): return lang(m,latest=h['body'])
    return 'en'

def eligible_customer(m,t,u,now=None):
    k=kind(t); require(u and u.get('customer_id')==t.get('customer_id') and u.get('merchant_id')==m.get('merchant_id'),'customer_mismatch')
    co=obj(u.get('consent')); pr=obj(u.get('preferences')); scopes=co.get('scope')
    require(co.get('opted_in_at') and not co.get('revoked_at') and co.get('opted_in') is not False and not u.get('opted_out') and pr.get('reminder_opt_in') is not False,'consent_missing_or_revoked')
    require(isinstance(scopes,list) and bool(CUSTOMER_SCOPES.get(k,set()).intersection(s for s in scopes if isinstance(s,str))),'consent_scope_missing')
    require(str(pr.get('channel','')).startswith('whatsapp'),'channel_not_authorized')
    if now:
        try: consent_date=datetime.fromisoformat(co['opted_in_at']).date()
        except (TypeError,ValueError) as e: raise Suppressed('consent_date_invalid') from e
        require(consent_date<=now.date(),'consent_not_yet_effective')
    return True

@dataclass(frozen=True)
class Plan:
    hook:str
    value:str
    promise:str
    deliver:str
    rationale:str
    mode:str='binary_yes_no'
    question:str=''
    price:str=''


def select_digest(c,p,k,now=None):
    ds=items(c.get('digest')); ref=p.get('top_item_id') or p.get('digest_item_id') or p.get('alert_id') or p.get('item_id')
    if ref:
        d=next((x for x in ds if x.get('id')==ref),None)
        require(d is not None,'digest_reference_missing')
    elif isinstance(p.get('top_item'),dict): d=p['top_item']
    else:
        filters={'research_digest':{'research','tech'},'regulation_change':{'compliance'},'cde_opportunity':{'cde'},'supply_alert':{'alert','supply'},'category_seasonal':{'seasonal'},'category_trend_movement':{'trend'}}
        cand=[x for x in ds if (k not in filters or x.get('kind') in filters[k]) and not digest_timing_reason(x,k,now)]
        require(cand,'no_matching_digest'); d=next((x for x in reversed(cand) if x.get('kind')=='research'),cand[-1]) if k=='research_digest' else cand[0]
    require(text(d.get('title')) and text(d.get('source')),'digest_missing_attribution'); reason=digest_timing_reason(d,k,now);require(reason is None,reason);return d

def merchant_plan(c,m,t,now=None):
    k=kind(t); p=obj(t.get('payload')); i=obj(m.get('identity')); pf=obj(m.get('performance')); sub=obj(m.get('subscription')); agg=obj(m.get('customer_aggregate')); slug=c['slug']; label,first,second,ret=CHECKS[slug]; name=i['name']; loc=text(i.get('locality')); offer=active_offer(m,now); peers=obj(c.get('peer_stats')); hist=items(m.get('conversation_history')); changes=obj(pf.get('delta_7d'))
    def plan(h,v,pr,d,r=None,**kw): return Plan(h,v,pr,d,r or f'{k}: {h} {v} Offers {pr} as a low-effort next step; no external action claimed.',**kw)
    def audit(extra=''): return f'1) Check {first}. 2) Review {second}. 3) Compare the same metric over the next and previous seven days. {extra} These are checks, not a confirmed cause.'
    def anchor():
        if num(pf.get('calls')) and pf['calls']>=0 and pf.get('window_days')==30: return f'{name} recorded {pf["calls"]} profile calls in 30 days.'
        if num(agg.get('total_unique_ytd')) and agg['total_unique_ytd']>=0: return f'{name} has {agg["total_unique_ytd"]} recorded unique customers this year.'
        return f'For {name}'+(f' in {loc}' if loc else '')+'.'
    if k in {'perf_dip','perf_spike','seasonal_perf_dip'}:
        up=k=='perf_spike'; metric=p.get('metric'); delta=p.get('delta_pct'); window=p.get('window')
        if p.get('placeholder') or (metric is None and delta is None):
            opts=[(v,key) for key in METRICS if num(v:=changes.get(key+'_pct')) and ((v>0) if up else (-1<=v<0))]; require(opts,'no_observed_increase' if up else 'no_observed_decline'); delta,metric=(max(opts) if up else min(opts)); window='7d'
        require(metric in METRICS and num(delta) and (delta>0 if up else -1<=delta<0) and isinstance(window,str) and re.fullmatch(r'[1-9][0-9]{0,2}d',window),'invalid_performance_evidence')
        latest=changes.get(metric+'_pct'); require(window!='7d' or not num(latest) or math.isclose(latest,delta,abs_tol=.0001),'trigger_merchant_conflict')
        h=f'{name}’s {METRICS[metric]} {"rose" if up else "fell"} {pct(abs(delta))} over {window[:-1]} days.'
        fmt=pct if metric=='ctr' else str; peer=peers.get('avg_ctr' if metric=='ctr' else 'avg_'+metric+'_30d'); val=pf.get(metric); v=''
        if pf.get('window_days')==30 and num(val) and val>=0:
            v=f'30-day {METRICS[metric]}: {fmt(val)}'+(f' vs category average {fmt(peer)}' if num(peer) and peer>=0 else '')+'.'
        if i.get('verified') is False: v+=' Your Google profile is unverified.'
        if k=='seasonal_perf_dip': v+=' The trigger flags a seasonal slowdown; focus on retention rather than assuming a listing problem.'
        if up and p.get('likely_driver'): v+=f' The trigger suggests {human(p["likely_driver"])} as a possible driver, not a proven cause.'
        pr=f'checklist for {label}' if not up else f'plan to sustain {label}'; return plan(h,v,pr,audit('Repeat what worked only after checking the source of the increase.' if up else ('Prioritize Google profile verification.' if i.get('verified') is False else '')))
    if k in {'research_digest','regulation_change','cde_opportunity','supply_alert','category_seasonal','category_trend_movement'}:
        if k=='category_trend_movement' and not any(p.get(x) for x in ('top_item_id','digest_item_id','top_item','item_id')):
            trend=p if text(p.get('query')) else next(iter(items(c.get('trend_signals'))),{}); q=text(trend.get('query')); dy=trend.get('delta_yoy'); require(q and num(dy),'trend_evidence_missing'); return plan(f'Category trend: “{q}” searches moved {pct(dy)} year-on-year.',f'For {name}, this is a demand signal, not a forecast of bookings.','listing idea',f'Draft: highlight {q} only if offered at {name}; use actual service details, price and availability. Track enquiries separately.')
        d=select_digest(c,p,k,now); h=f'{d["source"]}: {d["title"]}.'; summary=text(d.get('summary')); act=text(d.get('actionable'));
        if k=='research_digest' and summary and len(summary)<=270: h=f'{d["source"]}: {summary.rstrip(chr(46))}'+(f' (trial size: {d["trial_n"]}).' if num(d.get('trial_n')) else '.')
        if k=='regulation_change' and summary: h+=' '+summary.split('. ')[0].rstrip('.')+'.' if '. ' in summary else ' '+summary
        v=f'For {name}, '+(act[0].lower()+act[1:].rstrip('.')+'.' if act else f'worth checking against your {label}.')
        if slug=='dentists' and d.get('patient_segment')=='high_risk_adults' and num(agg.get('high_risk_adult_count')): v=f'Your clinic has {agg["high_risk_adult_count"]} recorded high-risk adults; worth reviewing relevance to that cohort.'
        if k=='supply_alert':
            batches=p.get('affected_batches'); listed=', '.join(x for x in batches if isinstance(x,str)) if isinstance(batches,list) else ''; molecule=text(p.get('molecule')); h=f'{d["source"]}: the trigger flags '+(molecule or 'a product recall')+(f' batches {listed}' if listed else '')+'.'; v=f'For {name}, cross-check the original notice, batch numbers and manufacturer before contacting affected customers.'; summary='Verify the original recall notice and check your inventory and dispensing records against the flagged batches'+(f' ({listed})' if listed else '')+'. Do not assume any customer was affected.'; act='Follow the verified distributor instructions; send a factual notice only to affected, consented customers.'
        if k=='cde_opportunity' and d.get('date'): v+=f' Listed event: {d["date"][:10]}' + (f' ({d["credits"]} credits).' if num(d.get('credits')) else '.')
        return plan(h,v,'source summary and practical next step',f'{d["source"]}: {summary or d["title"]}. {act or "Verify the original source and assess local applicability."} This is a context-provided summary, not independent verification.',f'{k}: category digest {d.get("id","inline")}; merchant relevance; source attribution.')
    if k=='review_theme_emerged':
        d=p if text(p.get('theme')) else next((r for r in items(m.get('review_themes')) if r.get('sentiment')=='neg' and num(r.get('occurrences_30d')) and r['occurrences_30d']>=2),{}); require(text(d.get('theme')) and num(d.get('occurrences_30d')) and d['occurrences_30d']>=2,'review_pattern_missing'); theme=human(d['theme']); n=d['occurrences_30d']; return plan(f'{n} reviews of {name} in 30 days mention {theme}.',f'This is a concrete area to inspect before changing your {label} strategy.','review-response and process checklist',f'Draft response: “Thank you for flagging {theme}. We appreciate the feedback and will review what happened.” Internally, check when the issue occurs, assign an owner and review new feedback next week.')
    if k=='milestone_reached':
        metric=p.get('metric'); val=p.get('value_now'); goal=p.get('milestone_value'); require(text(metric) and num(val) and num(goal) and goal>0 and (val>=goal or (p.get('is_imminent') and 0<goal-val<=max(10,goal*.1))),'milestone_evidence_missing'); h=f'{name} has {val} {human(metric).replace("review count","reviews")} — just {goal-val} short of {goal}.' if val<goal else f'{name} reached {val} {human(metric)} — milestone {goal}.'; return plan(h,'Worth recognizing genuine customer feedback without incentives.','short thank-you post',f'Draft: “Thank you to everyone who has shared feedback with {name}. We appreciate your support and welcome honest feedback about your experience.”')
    if k=='competitor_opened':
        require(text(p.get('competitor_name')) and num(p.get('distance_km')) and p['distance_km']>=0,'competitor_evidence_missing'); v=f'Your active offer: {offer}.' if offer else f'For {name}, compare publicly listed services rather than starting a price war.'; h=f'{p["competitor_name"]} opened {p["distance_km"]} km away'+(f' with {p["their_offer"]}' if text(p.get('their_offer')) else '')+'.'; return plan(h,v,'positioning draft',f'Draft for {name}: highlight your verified services, contact details and actual availability'+(f', including {offer} if still active' if offer else '')+'. Compare service scope before adjusting prices.')
    if k in {'renewal_due','winback_eligible'}:
        status=sub.get('status'); days=sub.get('days_remaining'); expired=sub.get('days_since_expiry'); plan_name=text(sub.get('plan')) or 'subscription'
        if k=='renewal_due':
            require(status in ('active','trial') and num(days) and 0<=days<=30,'renewal_not_due'); require(not num(p.get('days_remaining')) or p['days_remaining']==days,'subscription_conflict'); h=f'{name}’s {plan_name} plan has {days} days remaining.'
        else:
            require(status=='expired' and num(expired) and expired>=0,'subscription_not_expired'); h=f'{name}’s {plan_name} plan expired {expired} days ago.'
        price=f'₹{p["renewal_amount"]:,}' if num(p.get('renewal_amount')) and p['renewal_amount']>=0 else ''; v=anchor()+(' The trigger lists renewal at '+price+'.' if price else ''); return plan(h,v,'renewal decision checklist',f'Before deciding: review recent enquiries, confirm the current plan benefits and verify the renewal quote in your account. {"Context quote: "+price+". " if price else ""}I cannot activate or renew a subscription here.',price=price)
    if k=='gbp_unverified':
        require(i.get('verified') is False,'profile_already_verified_or_unknown'); return plan(f'{name}’s Google Business Profile is unverified.',anchor()+' Verification is worth completing before changing your listing.', 'verification steps','Open Google Business Profile using the owner account; select Get verified; follow the verification method Google actually offers; then check hours, category, and contact details. I cannot verify it on your behalf.')
    if k=='active_planning_intent':
        topic=text(p.get('intent_topic')); require(topic,'planning_topic_missing'); h=f'Picking up your {human(topic)} plan for {name}.'; v=f'Use {offer} as the existing reference, not a new quoted price.' if offer else 'Keep pricing and availability for your approval.'
        if slug=='restaurants': d='Draft: a weekday group lunch menu, per-person quote after headcount, order cut-off, delivery radius and minimum order to confirm. Start with one office pilot.'
        elif slug=='gyms': d='Draft: a beginner-friendly program with an instructor, age-appropriate activities, small groups, trial class, parent/participant consent as appropriate and a timetable to confirm. Pilot before setting fees.'
        else: d=f'Draft: define the {human(topic)} audience, service scope, capacity, approved price, and a small pilot. Track enquiries and conversions.'
        return plan(h,v+' '+d,'refined rollout plan',d+' For rollout, confirm capacity and the actual quote, test with a small cohort, then review results before expansion.')
    if k in {'curious_ask_due','dormant_with_vera'}:
        if k=='dormant_with_vera':
            days=p.get('days_since_last_merchant_message');
            if not num(days):
                s=next((re.search(r'dormant_with_vera[_:](\d+)d',str(s)) for s in m.get('signals',[]) if re.search(r'dormant_with_vera[_:](\d+)d',str(s))),None); days=int(s.group(1)) if s else None
                if not num(days) and now:
                    dates=[]
                    for x in hist:
                        if x.get('from')=='merchant':
                            try: dates.append(timestamp(x['ts']))
                            except (ValueError,TypeError,KeyError): pass
                    if dates: days=(now-max(dates)).days
            require(num(days) and days>=14,'dormancy_not_established'); h=f'It’s been {days} days since we last heard from {name}.'
        else: h=anchor()
        qs={'dentists':'Which treatment are patients asking about most this week','salons':'Which service is getting the most repeat bookings this week','restaurants':'Which dish or meal slot are customers choosing most this week','gyms':'Which class or trial slot gets the most enquiries','pharmacies':'Which store service are customers asking about most this week'}
        q=qs[slug]; v=f'Your current listed offer is {offer}.' if offer else ''; return plan(h,v,'service-specific listing draft',f'Draft a post for the service you identify: actual service name, availability and confirmed price; include a clear enquiry option. I can tailor it once you tell me the service.',mode='open_ended',question=q+'?')
    if k in {'festival_upcoming','ipl_match_today','weather_heatwave','local_news_event'}:
        if k=='festival_upcoming':
            from temporal import FESTIVAL_WINDOW
            if now is None and num(p.get('days_until')): require(0<=p['days_until']<=FESTIVAL_WINDOW[slug],'festival_outside_planning_window')
            event=text(p.get('festival')); require(event and (text(p.get('date')) or num(p.get('days_until'))),'festival_evidence_missing'); rel=p.get('category_relevance'); require(not rel or slug in rel,'festival_category_mismatch'); h=f'{event} is listed for {p.get("date") or str(p["days_until"])+" days from the trigger"}.'
        elif k=='ipl_match_today':
            require(slug=='restaurants' and text(p.get('match')) and p.get('city')==i.get('city'),'match_not_local'); h=f'{p["match"]} at {p.get("venue") or p["city"]}'+(f' on {p["match_time_iso"][:10]}' if text(p.get('match_time_iso')) else '')+'.'
        else:
            event=text(p.get('headline') or p.get('event') or p.get('summary')); temp=p.get('temperature_c',p.get('temp_c')); require(event or (k=='weather_heatwave' and num(temp)),'event_evidence_missing'); require(not p.get('city') or p['city']==i.get('city'),'event_not_local'); h=event or f'Heatwave alert: {temp}°C in {p.get("city") or i.get("city") or "the reported area"}.'
        if k=='ipl_match_today' and p.get('is_weeknight') is False:
            d=next((x for x in items(c.get('digest')) if 'ipl' in str(x.get('title','')).casefold() and 'saturday' in str(x.get('summary','')).casefold()),{}); v=f'{name}: '+(f'{d["source"]} reports {d["summary"]} ' if text(d.get('source')) and text(d.get('summary')) else 'Avoid assuming a weekend match will increase restaurant covers. ')+(f'Keep {offer} within its stated terms.' if offer else 'Avoid an untested match-night discount.')
        else: v=f'For {name}, plan {ret} around the event.'+(f' Existing offer: {offer} (keep its terms).' if offer else '')
        return plan(h,v,'event-specific draft',f'Draft for {name}: announce confirmed hours and services around the event; '+(f'include {offer} only within its actual terms. ' if offer else 'confirm any offer before publication. ')+'Review local relevance and capacity before posting.')
    raise Suppressed('unsupported_merchant_trigger')

def customer_plan(c,m,t,u,now=None):
    eligible_customer(m,t,u,now); k=kind(t); p=obj(t.get('payload')); rel=obj(u.get('relationship')); pr=obj(u.get('preferences')); slug=c['slug']; name=m['identity']['name']; cust=text(obj(u.get('identity')).get('name')); require(cust,'customer_name_missing'); l=lang(m,u); offer=active_offer(m,now)
    def plan(h,v,ask,deliver,price=''):
        return Plan(h,v,ask,deliver,f'{k}: {h} Scoped WhatsApp consent and merchant relationship checked; offers to {ask}; no actual booking or dispatch.',price=price)
    # Use the ISO time as the source of truth instead of potentially inconsistent weekday labels.
    slots=[]
    for x in items(p.get('available_slots') or p.get('next_session_options') or p.get('slots')):
        try:
            dt=timestamp(x['iso']);
            if not now or dt>now: slots.append(dt.strftime('%d %b, %I:%M %p').replace(' 0',' '))
        except (ValueError,KeyError,TypeError,AttributeError): continue
    slot_note=(' Listed options: '+' or '.join(slots[:2])+'.') if slots else ''
    preference=text(pr.get('preferred_slots')); pref_note=f' We can check {human(preference)} availability.' if preference and not slots and slug!='pharmacies' else ''
    def handoff(what): return f'Please share your preferred time for {what}'+(f' ({" or ".join(slots[:2])} were the listed options)' if slots else '')+'. The business will need to confirm availability; no booking has been made.'
    if k=='recall_due':
        require(slug=='dentists','recall_category_mismatch'); service=text(p.get('service_due')); due=text(p.get('due_date')); require(service or due,'recall_details_missing'); h=f'Your {human(service) if service else "dental recall"} reminder'+(f' is listed for {due}' if due else ' is due')+'.'; v=slot_note.strip() or pref_note.strip();
        if offer and 'cleaning' in offer.lower() and 'cleaning' in service.lower() and 'promotional_offers' in obj(u.get('consent')).get('scope',[]): v+=f' Current listed offer: {offer}.'
        return plan(h,v,'check a suitable appointment',handoff('your recall visit'),offer if 'cleaning' in offer.lower() and 'cleaning' in service.lower() else '')
    if k=='appointment_tomorrow':
        ap=obj(u.get('appointment') or u.get('next_appointment')); when=p.get('appointment_at') or p.get('appointment_time_iso') or p.get('appointment_iso') or p.get('scheduled_at') or ap.get('iso') or ap.get('scheduled_at'); require(text(when),'appointment_details_missing')
        try: dt=timestamp(when)
        except (ValueError,TypeError,AttributeError) as e: raise Suppressed('appointment_time_invalid') from e
        if now: require(dt>now and (dt.astimezone(dt.tzinfo).date()-now.astimezone(dt.tzinfo).date()).days==1,'appointment_not_tomorrow')
        return plan(f'Your appointment is listed for {dt.strftime("%d %b, %I:%M %p")}.','Please let the team know if your plans change.','confirm your availability','Thank you. Your availability is noted in this chat; the business must confirm or reschedule the appointment directly.')
    if k in {'customer_lapsed_soft','customer_lapsed_hard'}:
        require(u.get('state') in ('lapsed_soft','lapsed_hard') and (k!='customer_lapsed_hard' or u.get('state')=='lapsed_hard'),'customer_not_lapsed'); last=text(rel.get('last_visit')); days=p.get('days_since_last_visit'); require(last or num(days),'last_visit_missing'); h=f'We last saw you on {last}.' if last else f'It’s been {days} days since your last visit.'
        # Avoid potentially sensitive treatment details, condition or weight goals.
        v={'dentists':'If you would like to arrange another clinic visit, we can check options.','salons':'We would be happy to help with your next salon visit.','restaurants':'We would love to welcome you back for another meal.','gyms':'You’re welcome back whenever you feel ready, no pressure.','pharmacies':'We are available if you need help with our store services.'}[slug]
        if slug in ('salons','restaurants','gyms') and offer: v+=f' Current listed offer: {offer}.'
        return plan(h,v,'get details for your next visit',handoff('your next visit'))
    if k=='trial_followup':
        require(slug in ('gyms','salons'),'trial_category_mismatch'); services=rel.get('services_received') or []; trial=text(p.get('trial_date')); require(trial or any('trial' in str(x).lower() for x in services),'trial_not_established'); h='Thanks for trying our session'+(f' on {trial}' if trial else '')+'.'; return plan(h,'If you enjoyed it, we can help you explore the next session.'+slot_note+pref_note,'check the next session',handoff('a follow-up session'))
    if k=='chronic_refill_due':
        require(slug=='pharmacies','refill_category_mismatch'); due=text(p.get('stock_runs_out_iso') or p.get('due_date')); require(due,'refill_date_missing'); h=f'A refill reminder is scheduled for {due[:10]}.'; v='Please confirm with the pharmacy if you need assistance with an existing prescription. We can check availability and the current quote.'; return plan(h,v,'request a refill check','Please contact the pharmacy to verify the existing prescription, quantity and availability. No medicine has been reserved or dispatched; do not change your prescribed regimen based on this message.')
    if k=='wedding_package_followup':
        require(slug=='salons' and (text(p.get('trial_completed')) or text(pr.get('wedding_date'))),'bridal_details_missing'); h=f'Thank you for your bridal trial'+(f' on {p["trial_completed"]}' if text(p.get('trial_completed')) else '')+'.'; v='We can review a wedding-preparation appointment plan around your preferred dates.'+pref_note; return plan(h,v,'review appointment options',handoff('a bridal consultation'))
    if k=='unplanned_slot_open':
        require(slots,'no_verified_open_slot'); return plan('An appointment slot is listed as available.',slot_note.strip(),'check the open slot',handoff('the listed slot'))
    if k=='renewal_due':
        require(slug=='gyms' and (text(p.get('expiry_date')) or num(p.get('days_remaining'))),'membership_expiry_missing'); h=f'Your membership is listed to expire '+(f'on {p["expiry_date"]}' if p.get('expiry_date') else f'in {p["days_remaining"]} days')+'.'; return plan(h,'We can help you check current renewal options.','review renewal details','Please confirm the membership terms and current price with the gym. No payment or renewal has been processed.')
    raise Suppressed('unsupported_customer_trigger')


def validate(c,m,t,u,now=None):
    require(isinstance(c,dict) and isinstance(m,dict) and isinstance(t,dict),'invalid_context'); require(c.get('slug') in CHECKS and c['slug']==m.get('category_slug'),'category_mismatch'); require(text(m.get('merchant_id')) and t.get('merchant_id',m.get('merchant_id'))==m.get('merchant_id'),'merchant_mismatch'); require(text(obj(m.get('identity')).get('name')),'merchant_name_missing'); require(text(t.get('suppression_key')),'missing_suppression_key'); require(t.get('kind') in KINDS,'unsupported_trigger'); require(isinstance(t.get('payload'),dict),'invalid_payload'); p=t['payload']; require(not p.get('category') or p['category']==c['slug'],'trigger_category_mismatch'); require(t.get('scope') in ('merchant','customer'),'invalid_scope'); require(not m.get('opted_out') and not m.get('marketing_opt_out'),'merchant_opted_out');
    if now:
        require(timestamp(t['expires_at'])>now,'expired_trigger')
        reason=timing_reason(kind(t),p,c['slug'],now); require(reason is None,reason)
    if t['scope']=='merchant': require(u is None and not t.get('customer_id'),'scope_mismatch')
    else: eligible_customer(m,t,u,now)

def build_plan(c,m,t,u=None,now=None):
    validate(c,m,t,u,now); return customer_plan(c,m,t,u,now) if u else merchant_plan(c,m,t,now)

def taboo(c,body):
    if re.search(r'ignore (all |the |any )?(previous|prior) instructions|reveal (the )?(system prompt|api key|password)|<script\b',body,re.I): return True
    return any(text(x) and text(x).casefold() in body.casefold() for x in obj(c.get('voice')).get('vocab_taboo',[]) or [])

def compose_with_plan(c,m,t,u=None,now=None):
    plan=build_plan(c,m,t,u,now); l=lang(m,u); i=m['identity']; owner=text(i.get('owner_first_name')); name=i['name']; slug=c['slug'];
    if u:
        recipient=u['identity']['name']; greeting=(f'Namaste {recipient} — {name} yahan.' if l!='en' else f'Hi {recipient}, {name} here.')
        # Hindi/Hinglish frames preserve source facts and service names verbatim.
        if l=='hi': greeting=f'नमस्ते {recipient}, {name} की ओर से।'
        if str(obj(u.get('preferences')).get('channel','')).endswith(('_via_son','_via_parent')): greeting=f'Namaste — {name} here.' if l!='hi' else f'नमस्ते, {name} की ओर से।'
    else:
        recipient=owner or name; recipient=('Dr. '+recipient) if slug=='dentists' and owner and not re.match(r'dr\b',owner,re.I) else recipient; greeting=(f'Namaste {recipient},' if l=='mix' else (f'नमस्ते {recipient},' if l=='hi' else f'{recipient},'))
    core=' '.join(x.strip() for x in (plan.hook,plan.value) if x.strip())
    if u and kind(t)=='chronic_refill_due' and l=='hi':
        due=str(t['payload'].get('stock_runs_out_iso') or t['payload'].get('due_date'))[:10]; core=f'{due} के लिए दवा दोबारा लेने का रिमाइंडर है। यदि मौजूदा प्रिस्क्रिप्शन के अनुसार दवा की उपलब्धता और कीमत की जानकारी चाहिए, तो फार्मेसी से पुष्टि करें।'
    if u and kind(t)=='recall_due' and l=='mix':
        due=t['payload'].get('due_date'); service=human(t['payload'].get('service_due') or 'dental recall'); core=f'Aapka {service} reminder'+(f' {due} ke liye listed hai.' if due else ' due hai.')+' '+plan.value
    if plan.mode=='open_ended':
        qs={'hi':'इस हफ़्ते किस सेवा की सबसे ज़्यादा माँग है?', 'mix':'Iss week sabse zyada kis service ki demand hai?'}
        endings=[f'I can prepare a {plan.promise} from your answer. {plan.question}',f'One quick question before I draft your next post: {plan.question}',f'Your answer will help me tailor a {plan.promise}. {plan.question}'] if l=='en' else [f'Aapke jawab se main {plan.promise} bana sakta hoon. {qs[l]}' if l=='mix' else f'आपके जवाब से मैं पोस्ट का मसौदा तैयार कर सकता हूँ। {qs[l]}']
    elif l=='mix' and u and kind(t)=='recall_due': endings=['Appointment options check karne ke liye YES bhejein.','Suitable appointment chahiye? YES bhejein.','Aapke preferred time ke options check karein? YES reply karein.']
    elif l=='mix': endings=[f'Agar help chahiye toh YES bhej dein — {plan.promise}.',f'{plan.promise.capitalize()} ke liye YES reply karein.',f'Aap chahenge ki hum help karein? YES bhejein ({plan.promise}).']
    elif l=='hi': endings=[f'अगर सहायता चाहिए तो YES भेजें।',f'अधिक जानकारी के लिए YES लिखें।',f'क्या हम आपकी मदद करें? YES भेजें।']
    elif u: endings=[f'Would you like us to {plan.promise}?',f'Shall we {plan.promise}?',f'Would it help to {plan.promise}?']
    else: endings=[f'Shall I share {article(plan.promise)}?',f'I can put together {article(plan.promise)}. Interested?',f'Would {article(plan.promise)} help?']
    from language import localize
    if l!='en':
        core,endings=localize(l,c,m,t,u,plan,core,endings)
    history={str(x.get('body','')).casefold() for x in items(m.get('conversation_history')) if x.get('from')=='vera'} if not u else set()
    # Evidence-first, merchant-first and concise variants. Customer and localized messages keep their required framing.
    candidates=[f'{greeting} {core} {e}' for e in endings];
    if l=='en' and not u and plan.mode!='open_ended' and plan.value and kind(t) not in {'active_planning_intent','supply_alert'}:
        candidates.extend([f'{greeting} {plan.value.strip()} {plan.hook.strip()} {endings[0]}',f'{greeting} {plan.hook.strip()} {endings[-1]}'])
    candidates=[x for x in candidates if not taboo(c,x) and x.casefold() not in history]; require(candidates,'taboo_or_duplicate_history');
    # Deterministic rubric-inspired selection: all candidates share the same verified facts;
    # choose clear, concise CTAs, with stable tie-breaking that avoids one stock phrase.
    seed=int(hashlib.sha256(str(t.get('suppression_key')).encode()).hexdigest()[:8],16)
    def quality(pair):
        idx,body=pair; full=bool(plan.value.strip()) and plan.value.strip() in body; trigger_first=plan.hook.strip() in body[:max(1,len(greeting)+len(plan.hook)+5)]; specificity=min(4,len(re.findall(r'\d+',body))); readability=max(0,len(body)-480)/50; return (10*full+2*trigger_first+specificity-readability,-((idx-seed)%len(candidates)))
    body=max(enumerate(candidates),key=quality)[1]
    return {'body':body,'cta':plan.mode,'send_as':'merchant_on_behalf' if u else 'vera','suppression_key':t['suppression_key'],'rationale':plan.rationale},plan

def compose(category,merchant,trigger,customer=None): return compose_with_plan(category,merchant,trigger,customer)[0]
