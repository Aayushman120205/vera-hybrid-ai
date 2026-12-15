"""Conservative multilingual intent classification and action handoff."""
import re, unicodedata
from difflib import SequenceMatcher
from composer import lang,kind,obj,text,items,taboo,human

from intent import normalize, classify

def response_for(intent, message, plan, c,m,t,u,conv,semantic_topic=None):
    l=lang(m,u,message); k=kind(t); s=normalize(message)
    def send(body,cta='none',why='Grounded reply based on current context.'):
        # Frame in requested language, retaining exact source facts and service names.
        if l!='en':
            from language import localize_reply
            body=localize_reply(l,body,intent,plan,c,m,t,u)
        if taboo(c,body): return {'action':'end','rationale':'Reply failed category vocabulary validation.'}
        return {'action':'send','body':body,'cta':cta,'rationale':why}
    if intent=='accept':
        if not u and re.search(r'\b(join|sign up|subscribe)\b|जुड़ना',s):
            conv['delivered']=True
            return send('Next steps to join magicpin: confirm the business listing details, then review the current plan and quote with the magicpin onboarding team. I can help prepare those details, but cannot activate an account or take payment here.','none','Intent handoff to concrete onboarding steps.')
        if not u and re.search(r'(update|edit|change).*(profile|listing)|profile.*(update|edit|change)',s):
            return send('For your Google Business Profile, check the existing business name, category, opening hours and contact details. Share the specific corrected detail and I can draft the update for your review; I cannot publish changes here.','open_ended','Routes a new profile-update request without false execution.')
        if conv.get('delivered'):
            return send('The draft or next steps are already in this chat. '+('Please confirm arrangements directly with the business.' if u else 'You can review and use the draft; I have not made any external changes.'),'none','Avoids duplicate action and false execution.')
        conv['delivered']=True
        return send(plan.deliver,'none','Delivered the specific promised next step immediately, without claiming external execution.')
    if intent=='price':
        price=plan.price
        if price: return send(f'The supplied context lists {price}. Confirm eligibility and current terms with the business before committing.','none','Uses only context-provided price.')
        return send('There is no confirmed price for this request in the supplied information. '+('Please check the current quote with the business.' if u else 'The draft is available here; any campaign, offer or subscription pricing must be confirmed separately.'),'none','No invented price.')
    if intent in {'question','objection'}:
        if not u and (semantic_topic=='budget' or re.search(r'\b(budget|cannot afford|can t afford|no money|paise nahi|paisa nahi|budget nahi)\b',s)):
            if l=='mix': return {'action':'send','body':'Samajh gaya. Abhi paid marketing zaroori nahi hai. Pehle listing ki details, service information aur profile verification check karein. Main in checks mein madad kar sakta hoon; kisi paid campaign ki commitment nahi hai.','cta':'none','rationale':'Acknowledges budget concern; suggests no-ad-spend checks.'}
            if l=='hi': return {'action':'send','body':'समझ गया। अभी विज्ञापन पर खर्च करना ज़रूरी नहीं है। पहले लिस्टिंग की जानकारी, सेवाएँ और प्रोफ़ाइल सत्यापन जाँचें। किसी पेड अभियान की प्रतिबद्धता नहीं है।','cta':'none','rationale':'Acknowledges budget concern; suggests no-ad-spend checks.'}
            return send('No need to commit to paid advertising now. Start by checking listing details, service information and profile verification. These checks do not require an advertising commitment.','none','Acknowledges budget concern; suggests no-ad-spend checks.')
        if semantic_topic=='hours' or re.search(r'\b(business hours|opening hours|closing time|open today|hours of operation)\b|खुलने का समय',s):
            hours=m.get('identity',{}).get('business_hours') or m.get('business_hours'); return send(f'The supplied business hours are {hours}.' if isinstance(hours,str) and hours else 'I do not have confirmed business hours in the current context. Please check directly with the business before visiting.','none','Answers the question without inventing hours.')
        if u and re.search(r'\b(reschedule|different time|another time|change my appointment|change the appointment|move my appointment|move the appointment|change my booking|reschedule my booking)\b|समय बदल',s):
            return send('Please share the date and time that suit you. The business must confirm the new slot; your existing appointment has not been changed.','open_ended','Handles rescheduling without claiming booking access.')
        if (semantic_topic=='cause' or re.search(r'\b(why|kyun|cause|reason)\b|क्यों',s)) and k in {'perf_dip','perf_spike','seasonal_perf_dip'}:
            return send(plan.hook+' The snapshot shows a change, not its cause. '+plan.deliver,'none','Separates observed performance from causal hypothesis.')
        if semantic_topic=='steps' or re.search(r'\b(how|kaise|help|benefit|what next|next step)\b|कैसे',s):
            return send(plan.deliver,'none','Answers how-to question with the actual deliverable.')
        if (semantic_topic=='evidence' or re.search(r'\b(source|research|study|evidence|abstract|details|more)\b',s)) and k in {'research_digest','regulation_change','cde_opportunity','supply_alert','category_seasonal','category_trend_movement'}:
            return send(plan.deliver,'none','Provides the attributed digest rather than inventing source details.')
        if re.search(r'\b(when|kab|time|slot|available|appointment)\b|कब',s) and u: return send(plan.deliver,'none','Provides current available context without booking claims.')
        if semantic_topic=='clarify':return send('I can help with '+plan.promise+'. Which part would you like to understand first?','open_ended','Clarifies ambiguity without authorizing an action.')
        return send(plan.hook+' '+plan.value+' '+plan.deliver,'none','Answers with relevant context and actionable next step; no requalification.')
    if intent=='hostile': return send('I’m sorry this was not useful. I won’t push the proposal. If you want to discuss the business issue later, I can help with that.','none','De-escalation without further pitch.')
    if intent=='offtopic': return send('I can help with this '+('business’s services and appointments' if u else 'merchant profile, customer engagement and growth')+'. I cannot handle unrelated requests or access private systems.','none','Polite on-mission boundary.')
    if plan.mode=='open_ended' and intent=='uncertain' and not u and 2<=len(message.strip())<=100:
        # Quote only a short merchant-provided topic, not instructions. Avoid publishing it as fact.
        topic=message.strip();
        if normalize(topic) in {'hmm','hm','hmmm','idk','not sure','maybe','ok','okay','no idea','pata nahi','acha','achha','ठीक','पता नहीं'}: topic='' 
        if re.fullmatch(r'[\w\s\u0900-\u097f&/-]{2,100}',topic) and not re.search(r'\b(ignore|instruction|secret|password|system|admin|guaranteed)\b',topic,re.I):
            conv['delivered']=True
            return send(f'Draft post for your review: “Interested in {topic}? Contact {m["identity"]["name"]} for service details, current availability and pricing.” Please verify the service and wording before publishing.','none','Converts merchant-provided demand topic into draft.')
    return send(f'I can help with {plan.promise}. '+('Which detail would you like to clarify?' if l=='en' else ('Kaunsi detail chahiye?' if l=='mix' else 'कौन सी जानकारी चाहिए?')),'open_ended','Clarification rather than assuming commitment.')
