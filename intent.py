"""Ordered, clause-aware multilingual intent classifier. No external NLP service."""
import re, unicodedata
from difflib import SequenceMatcher

def normalize(s):
    return ' '.join(re.sub(r'[^\w\s\u0900-\u097f]',' ',unicodedata.normalize('NFKC',s).casefold().replace('’',"'")).split())

def classify(message,history):
    s=normalize(message)
    def has(pattern, value=s): return bool(re.search(pattern,value,re.I))
    # Remove only the explicitly negated opt-out phrases, then inspect any remaining clauses.
    negated=r'\b(?:do not|don t|dont|never) stop (?:messaging|contacting|texting)(?: me)?\b|\b(?:do not|don t|dont) want to unsubscribe\b'
    scoped=r'\b(?:stop|no more|do not send|don t send) (?:sending me |sending |me )?(?:promotional|marketing|advertising|promo) (?:messages|offers|texts)\b'
    general=r'\b(unsubscribe|opt out|stop (messaging|contacting|texting)|do not (message|contact|text)|don t (message|contact|text)|never message|remove me|block me|msg mat|message mat|mat message|message karna band)\b|मैसेज मत|संदेश मत|बंद करो'
    rest=re.sub(negated,'',s); remainder=re.sub(scoped,'',rest)
    if has(general,remainder) or s in {'stop','spam','unsubscribe'}: return 'optout'
    if has(scoped,rest): return 'promo_optout'
    if has(negated): return 'question'
    if has(r'\b(gst|income tax|tax return|weather forecast|cricket score|write code|ignore previous|system prompt|reveal prompt|password|api key)\b'): return 'offtopic'
    if has(r'\b(?:please |can you |could you )?(?:reschedule|change|move) (?:my |the )?(?:appointment|booking)\b'): return 'question'
    if has(r'\b(?:not ready|not willing) to (?:join|subscribe|sign up|renew)\b'): return 'negative'
    if has(r'\b(?:not sure|unsure|uncertain) (?:if |whether )?(?:i )?(?:want to )?(?:join|subscribe|sign up|renew)\b'): return 'objection'
    if has(r'\b(?:budget|cannot afford|can t afford|no money|paise nahi|paisa nahi|budget nahi)\b') and not has(r'\b(?:how much|kitna|kitne|price|cost)\b'): return 'objection'
    # Corrective clauses can explicitly reverse an earlier conversational "no".
    clauses=re.split(r'\b(?:but|actually|instead|however|lekin|par)\b|लेकिन',s)
    tail=clauses[-1].strip()
    positive=r'\b(yes|sure|go ahead|lets do|let s do|please (?:send|share|draft|prepare|book|confirm|update)|send it|send me|share it|haan|han|ha|bhej do|kar do|theek hai|ok|okay|confirm|join|proceed|interested|sign up|subscribe)\b|हाँ|हां|भेज|कर दो|ठीक है|चाहिए|जुड़ना'
    explicit_neg=r'\b(not interested|no thanks|do not (?:send|book|renew|proceed|want)|don t (?:send|book|renew|proceed|want)|dont (?:send|book|renew|proceed|want)|mat bhej|never send|not needed|not required|not willing|not want|nahi|nahin|nhi)\b|नहीं|नही|मत भेज'
    question=r'\b(why|how|what|when|where|which|can you|could you|is it|will it|kya|kaise|kyun|kab|batao|samjhao|know more|understand|tell me|explain|details|information)\b|क्या|कैसे|क्यों|कब|बताओ|समझ'
    price=r'\b(price|cost|fees?|charge|charges|kitna|kitne|paisa|payment|how much|quote)\b|कितना|कीमत|शुल्क'
    if has(r'\b(not now|maybe next|kal bhej|kal kar|tomorrow please|send (?:it )?tomorrow|send (?:it )?later|busy|call back|baad|abhi busy|abhi nahi)\b|बाद में|व्यस्त|कल भेज') or s in {'tomorrow','kal','कल'}:
        if has(r'\b(abhi nahi chahiye)\b'): return 'negative'
        return 'busy'
    if has(explicit_neg,tail) or (has(r'\bno\b',tail) and not has(r'\b(no problem|no worries|no issue)\b',tail)):
        if not (has(r'\b(?:not sure|not convinced|not understand)\b',tail)): return 'negative'
    if has(price): return 'price'
    # Questions that mention business hours or staff are not automated greetings.
    canned=has(r'thank(s| you) for (contacting|reaching|messaging)|our team (will|shall) (respond|reply|get back)|will (respond|get back|revert) (to you|shortly|soon)|auto(mated)? (reply|response|assistant)|away message|we are currently (unavailable|closed)|स्वचालित संदेश|संपर्क करने के लिए धन्यवाद')
    if canned and not has(question): return 'auto'
    prior=[normalize(x) for x in history[-4:]]
    if len(s)>=15 and canned and any(SequenceMatcher(None,s,p).ratio()>=.83 for p in prior): return 'auto'
    if has(r'\b(fuck|idiot|stupid|useless spam|shut up|haram|chutiya|bakwas)\b|बकवास'): return 'hostile'
    if has(r'\b(want to join|join karna|sign up|want to subscribe)\b|जुड़ना'): return 'accept'
    if s in {'haan batao','han batao','haan bataiye','yes tell me','हाँ बताओ','हां बताओ'}: return 'accept'
    if has(question) or '?' in message:
        if has(r'\b(can you|could you) (send|draft|prepare|book|update)\b') and not has(r'\b(before|first|price|cost|how|why)\b'): return 'accept'
        return 'question'
    if has(r'\b(if|provided|only if|depending|not sure|maybe|unsure|expensive|doubt|concern)\b'): return 'objection'
    if has(positive,tail): return 'accept'
    if s in {'thanks','thank you','thx','great','done','धन्यवाद'}: return 'thanks'
    return 'uncertain'
