"""Clock-independent static composition; conservative live timing policies (IST)."""
from datetime import date, datetime, timedelta, timezone
IST=timezone(timedelta(hours=5,minutes=30))
FESTIVAL_WINDOW={'dentists':21,'salons':60,'restaurants':30,'gyms':30,'pharmacies':30}

def date_value(value):
    if not isinstance(value,str) or not value: return None
    try:
        if len(value)==10: return date.fromisoformat(value)
        d=datetime.fromisoformat(value.replace('Z','+00:00'))
        return d.astimezone(IST).date() if d.tzinfo else d.date()
    except ValueError: return None

def timing_reason(k,p,slug,now):
    if now is None: return None
    today=now.astimezone(IST).date()
    def range_check(field,lo,hi,reason):
        if field not in p: return None
        d=date_value(p[field]); return reason if d is None or not lo<=(d-today).days<=hi else None
    if k=='festival_upcoming':
        if p.get('date'): return range_check('date',0,FESTIVAL_WINDOW[slug],'festival_outside_planning_window')
        days=p.get('days_until'); return 'festival_outside_planning_window' if type(days) not in (int,float) or not 0<=days<=FESTIVAL_WINDOW[slug] else None
    if k=='recall_due':
        return range_check('last_service_date',-3650,0,'recall_service_in_future') or range_check('due_date',-90,30,'recall_outside_reminder_window')
    if k=='ipl_match_today': return range_check('match_time_iso',0,0,'match_not_today')
    if k=='wedding_package_followup': return range_check('wedding_date',0,90,'wedding_outside_planning_window') or range_check('trial_completed',-365,0,'trial_date_invalid')
    if k=='trial_followup': return range_check('trial_date',-30,0,'trial_outside_followup_window')
    if k=='competitor_opened': return range_check('opened_date',-90,0,'competitor_outside_recent_window')
    if k=='chronic_refill_due': return range_check('stock_runs_out_iso',-14,14,'refill_outside_reminder_window') or range_check('due_date',-14,14,'refill_outside_reminder_window')
    if k in {'weather_heatwave','local_news_event'}: return range_check('date',-2,7,'event_outside_relevant_window') or range_check('event_date',-2,7,'event_outside_relevant_window')
    return None

def digest_timing_reason(d,k,now):
    """Publication metadata and explicit source dates; never mistake effective date for publication."""
    if now is None:return None
    import re,calendar
    today=now.astimezone(IST).date()
    for field in ('published_at','published_date','publication_date','released_at','release_date','issued_at','issued_date'):
        if d.get(field):
            dt=date_value(d[field])
            if dt is None:return 'digest_publication_invalid'
            if 'T' in str(d[field]):
                try:
                    instant=datetime.fromisoformat(d[field].replace('Z','+00:00'))
                    if instant.tzinfo is not None and instant>now:return 'digest_not_yet_published'
                except (TypeError,ValueError):return 'digest_publication_invalid'
            return 'digest_not_yet_published' if dt>today else None
    source=str(d.get('source',''))
    iso=re.search(r'\b(20\d\d-\d\d-\d\d)\b',source)
    if iso:
        dt=date_value(iso.group(1))
        if dt is None or dt>today:return 'digest_not_yet_published'
    months={name.lower():i for i in range(1,13) for name in (calendar.month_abbr[i],calendar.month_name[i])}
    match=re.search(r'\b('+'|'.join(months)+r')\.?\s+(20\d\d)\b',source,re.I)
    if match and date(int(match[2]),months[match[1].lower()],1)>today:return 'digest_not_yet_published'
    if k=='cde_opportunity' and d.get('date'):
        dt=date_value(d['date'])
        if dt is None or not 0<=(dt-today).days<=90:return 'education_event_outside_window'
    return None
