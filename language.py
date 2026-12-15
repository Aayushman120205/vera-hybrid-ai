"""Field-preserving Hindi/Hinglish realization. Source quotations are not translated speculatively."""
import re
from temporal import date_value

# English source quotations and named services remain intact; local framing is authored, not transliterated.
def localize(l,c,m,t,u,plan,core,endings):
    from composer import kind,pct,num,obj,human
    k=kind(t); p=t['payload']; hi=l=='hi'; name=m['identity']['name']; slug=c['slug']
    metrics={'calls':('प्रोफ़ाइल कॉल','profile calls'),'views':('प्रोफ़ाइल व्यू','profile views'),'directions':('दिशा पूछने वाले अनुरोध','direction requests'),'ctr':('क्लिक दर','click-through rate'),'leads':('पूछताछ','leads')}
    if k in {'perf_dip','perf_spike','seasonal_perf_dip'}:
        match=re.search(r' (rose|fell) ([\d.]+%) over (\d+) days',plan.hook)
        if match:
            direction,change,days=match.groups(); metric=next((key for key,(_,en) in metrics.items() if en in plan.hook),'calls'); label=metrics[metric][0 if hi else 1]; up=direction=='rose'
            core=(f'{name} की {label} पिछले {days} दिनों में {change} {"बढ़ीं" if up else "घटीं"}।' if hi else f'Pichhle {days} din mein {name} ki {label} {change} {"badhi" if up else "kam hui"}.')
            match2=re.search(r'30-day .*?: ([\d.%]+)(?: vs category average ([\d.%]+))?',plan.value)
            if match2:
                a,b=match2.groups(); core+= (f' 30 दिन का आँकड़ा: {a}'+(f', श्रेणी का औसत {b}' if b else '')+'।' if hi else f' 30 din ka figure {a} hai'+(f', category average {b}' if b else '')+'.')
            if m['identity'].get('verified') is False: core+= ' Google प्रोफ़ाइल अभी सत्यापित नहीं है।' if hi else ' Google profile abhi verified nahi hai.'
            endings=['लिस्टिंग की तीन ज़रूरी जाँचें भेजूँ?' if hi else 'Listing ki 3 zaroori checks bhej doon?']
    elif k in {'research_digest','regulation_change','cde_opportunity','supply_alert','category_seasonal','category_trend_movement'}:
        core=(f'आपके व्यवसाय के लिए यह जानकारी उपयोगी हो सकती है। स्रोत का मूल सार: {plan.hook}' if hi else f'Aapke business ke liye ye update kaam ka ho sakta hai. Source ka original saar: {plan.hook}')
        # Preserve high-risk cohort and other numerical qualifiers if present.
        if 'high-risk adults' in plan.value:
            n=re.search(r'\d+',plan.value)
            if n: core+= f' आपके क्लिनिक में {n.group()} high-risk वयस्क दर्ज हैं।' if hi else f' Aapke clinic mein {n.group()} high-risk adults darj hain.'
        endings=['स्रोत का सार और अगला व्यावहारिक कदम भेजूँ?' if hi else 'Source ka summary aur practical next step bhej doon?']
    elif k in {'curious_ask_due','dormant_with_vera'}:
        qs={'dentists':('इस हफ़्ते मरीज़ किस इलाज के बारे में सबसे ज़्यादा पूछ रहे हैं?','Iss hafte patients kis treatment ke baare mein sabse zyada pooch rahe hain?'),'salons':('किस सेवा की दोबारा बुकिंग सबसे ज़्यादा हो रही है?','Kis service ki repeat booking sabse zyada ho rahi hai?'),'restaurants':('इस हफ़्ते सबसे पसंदीदा डिश या खाने का समय कौन सा है?','Iss hafte kaunsi dish ya meal slot sabse popular hai?'),'gyms':('किस क्लास या ट्रायल की सबसे ज़्यादा पूछताछ आ रही है?','Kis class ya trial ki sabse zyada enquiries aa rahi hain?'),'pharmacies':('ग्राहक किस स्टोर सेवा के बारे में सबसे ज़्यादा पूछ रहे हैं?','Customers kis store service ke baare mein sabse zyada pooch rahe hain?')}
        d=re.search(r'It’s been (\d+) days',plan.hook)
        core=(f'पिछली बातचीत को {d.group(1)} दिन हो गए हैं।' if hi else f'Pichhli baat ko {d.group(1)} din ho gaye hain.') if d else (f'{name} के लिए अगली पोस्ट ग्राहक की वास्तविक माँग पर बनाएँ।' if hi else f'{name} ki agli post actual customer demand par banate hain.')
        endings=[qs[slug][0 if hi else 1]]
    elif k=='gbp_unverified':
        core=f'{name} की Google Business Profile अभी सत्यापित नहीं है। पहले सत्यापन करें, फिर लिस्टिंग में बदलाव देखें।' if hi else f'{name} ki Google Business Profile abhi verified nahi hai. Listing badalne se pehle verification karna useful rahega.'
        endings=['सत्यापन के चरण भेजूँ?' if hi else 'Verification ke steps bhej doon?']
    elif k in {'renewal_due','winback_eligible'} and not u:
        sub=m.get('subscription',{}); days=sub.get('days_remaining' if k=='renewal_due' else 'days_since_expiry'); label=sub.get('plan') or 'subscription'
        core=(f'{name} का {label} प्लान '+(f'{days} दिन में समाप्त होगा।' if k=='renewal_due' else f'{days} दिन पहले समाप्त हुआ था।')) if hi else (f'{name} ka {label} plan '+(f'{days} din mein expire hoga.' if k=='renewal_due' else f'{days} din pehle expire hua tha.'))
        if plan.price: core+= f' दी गई नवीनीकरण राशि {plan.price} है।' if hi else f' Di gayi renewal amount {plan.price} hai.'
        endings=['नवीनीकरण से पहले क्या जाँचें, उसकी सूची भेजूँ?' if hi else 'Renewal se pehle kya check karein, uski list bhej doon?']
    elif u and k in {'recall_due','appointment_tomorrow','trial_followup','chronic_refill_due','customer_lapsed_soft','customer_lapsed_hard','wedding_package_followup','unplanned_slot_open','renewal_due'}:
        if k=='recall_due':
            service=human(p.get('service_due') or 'dental recall'); due=p.get('due_date'); core=(f'आपकी {service} की याद दिलाना है'+(f' ({due})' if due else '')+'।' if hi else f'Aapke {service} ka reminder hai'+(f' ({due})' if due else '')+'.')
        elif k=='appointment_tomorrow':
            slot=plan.hook.removeprefix('Your appointment is listed for ').rstrip('.');core=f'आपकी अपॉइंटमेंट {slot} के लिए दर्ज है।' if hi else f'Aapki appointment {slot} ke liye darj hai.'
        elif k=='chronic_refill_due':
            due=str(p.get('stock_runs_out_iso') or p.get('due_date'))[:10];core=f'{due} के लिए रिफ़िल रिमाइंडर है। मौजूदा प्रिस्क्रिप्शन की उपलब्धता फार्मेसी से पूछ सकते हैं।' if hi else f'{due} ka refill reminder hai. Maujooda prescription ki availability pharmacy se confirm kar sakte hain.'
        elif k=='trial_followup': core=f'ट्रायल में आने के लिए धन्यवाद'+(f' ({p["trial_date"]})' if p.get('trial_date') else '')+'।' if hi else 'Trial mein aane ke liye shukriya'+(f' ({p["trial_date"]})' if p.get('trial_date') else '')+'.'
        elif k in {'customer_lapsed_soft','customer_lapsed_hard'}:
            last=obj(u.get('relationship')).get('last_visit'); core=(f'आपकी पिछली विज़िट {last} को थी।' if hi else f'Aapki pichhli visit {last} ko thi.') if last else plan.hook
        elif k=='wedding_package_followup': core='ब्राइडल ट्रायल के लिए धन्यवाद।' if hi else 'Bridal trial ke liye shukriya.'
        elif k=='unplanned_slot_open': core='एक अपॉइंटमेंट स्लॉट उपलब्ध बताया गया है।' if hi else 'Ek appointment slot available bataya gaya hai.'
        else: core=plan.hook # preserve membership expiry if not otherwise localized
        slots=re.search(r'Listed options: ([^.]+)',plan.value)
        if slots: core+=(f' दिए गए समय: {slots.group(1)}।' if hi else f' Diye gaye time: {slots.group(1)}.')
        offer=re.search(r'Current listed offer: (.+)',plan.value)
        if offer: core+=(' मौजूदा ऑफ़र: ' if hi else ' Maujooda offer: ')+offer.group(1)
        endings=[('क्या हम उपलब्ध विकल्पों की पुष्टि करने में मदद करें?' if hi else 'Available options confirm karne mein help karein?') if k!='appointment_tomorrow' else ('क्या आप इस समय आ पाएँगे?' if hi else 'Kya aap is time aa payenge?')]
    elif k=='competitor_opened':
        core=f'{p["competitor_name"]} ने {p["distance_km"]} किमी दूर शुरुआत की है।' if hi else f'{p["competitor_name"]} {p["distance_km"]} km door khula hai.'
        if p.get('their_offer'): core+=(' उनका दिया गया ऑफ़र: ' if hi else ' Unka listed offer: ')+str(p['their_offer'])+'.'
        if plan.value.startswith('Your active offer:'): core+=(' आपका मौजूदा ऑफ़र: ' if hi else ' Aapka active offer: ')+plan.value.removeprefix('Your active offer: ')
        endings=['अपनी सेवाओं को अलग दिखाने के लिए पोस्ट का मसौदा भेजूँ?' if hi else 'Apni services ko alag dikhane ke liye post ka draft bhej doon?']
    elif k=='milestone_reached':
        metric=human(p.get('metric'));val=p.get('value_now');goal=p.get('milestone_value');core=(f'{name} का {metric} अब {val} है। ' if hi else f'{name} ka {metric} ab {val} hai. ')
        core+= (f'{goal} तक पहुँचने में {goal-val} बाकी हैं।' if hi else f'{goal} tak pahunchne mein {goal-val} baaki hain.') if val<goal else (f'{goal} का लक्ष्य पूरा हुआ।' if hi else f'{goal} ka milestone poora hua.')
        endings=['ग्राहकों के लिए धन्यवाद पोस्ट का मसौदा भेजूँ?' if hi else 'Customers ke liye thank-you post ka draft bhej doon?']
    elif k=='active_planning_intent':
        topic=human(p.get('intent_topic'));core=f'{name} के {topic} की योजना पर आगे बढ़ें।' if hi else f'{name} ke {topic} plan par aage badhte hain.'
        if slug=='restaurants': core+= ' पहले समूह के लिए लंच मेनू, लोगों की संख्या, ऑर्डर की अंतिम समय सीमा और डिलीवरी की दूरी पक्की करें। एक ऑफिस से शुरुआत करें।' if hi else ' Pehle group lunch menu, headcount, order cutoff aur delivery radius confirm karein. Ek office se pilot shuru karein.'
        elif slug=='gyms': core+= ' प्रशिक्षक, उम्र के अनुसार गतिविधियाँ, छोटे समूह और ट्रायल क्लास तय करें। जहाँ ज़रूरी हो, अभिभावक की सहमति लें। फीस तय करने से पहले छोटा पायलट करें।' if hi else ' Instructor, age-appropriate activities, small groups aur trial class tay karein. Jahaan zaroori ho, parent consent lein. Fees tay karne se pehle chhota pilot karein.'
        else: core+= ' सेवा, ग्राहक समूह, क्षमता और वास्तविक कीमत पक्की करें।' if hi else ' Service, customer group, capacity aur actual price confirm karein.'
        endings=['पूरा पायलट प्लान भेजूँ?' if hi else 'Poora pilot plan bhej doon?']
    elif k in {'festival_upcoming','ipl_match_today','weather_heatwave','local_news_event'}:
        # Localized event framing with exact supplied event quotation.
        core=(f'दिए गए स्थानीय इवेंट की जानकारी: {plan.hook} {name} की उपलब्ध सेवाओं और समय के हिसाब से योजना बनाना उपयोगी रहेगा।' if hi else f'Diye gaye local event ki update: {plan.hook} {name} ki available services aur timing ke hisaab se plan karna useful rahega.')
        # Keep weekend-match caution and offer constraints verbatim, not a fabricated translation.
        if plan.value: core+=' '+plan.value
        endings=['इवेंट के लिए पोस्ट का मसौदा भेजूँ?' if hi else 'Event ke liye post ka draft bhej doon?']
    elif k=='review_theme_emerged':
        d=re.search(r'^(\d+) reviews.*?mention (.+)\.$',plan.hook)
        if d: core=f'{name} की पिछले 30 दिन की {d.group(1)} समीक्षाओं में {d.group(2)} का ज़िक्र है।' if hi else f'{name} ki pichhle 30 din ki {d.group(1)} reviews mein {d.group(2)} ka zikr hai.'
        endings=['जवाब का मसौदा और सुधार की सूची भेजूँ?' if hi else 'Review reply ka draft aur improvement checklist bhej doon?']
    else:
        # Untranslated source-backed detail is retained, rather than losing or inventing facts.
        endings=['इस बारे में व्यावहारिक अगला कदम भेजूँ?' if hi else 'Iske liye practical next step bhej doon?']
    return core,endings

def localize_reply(l,body,intent,plan,c,m,t,u):
    """Localize common reply intents and performance checks. Keep unsupported translations as quoted facts."""
    hi=l=='hi'; from composer import kind,CHECKS
    if 'Next steps to join magicpin' in body:
        return ('magicpin से जुड़ने के लिए पहले व्यवसाय की लिस्टिंग की जानकारी पक्की करें। फिर onboarding टीम से मौजूदा प्लान और कीमत की पुष्टि करें। मैं विवरण तैयार करने में मदद कर सकता हूँ, लेकिन अकाउंट चालू नहीं कर सकता या भुगतान नहीं ले सकता।' if hi else 'magicpin join karne ke liye pehle business listing ki details confirm karein. Phir onboarding team se current plan aur quote confirm karein. Main details taiyar karne mein help kar sakta hoon, lekin yahan account activate ya payment nahi kar sakta.')
    if 'no confirmed price' in body:
        return ('अभी इस अनुरोध की पक्की कीमत उपलब्ध नहीं है। आगे बढ़ने से पहले व्यवसाय या संबंधित टीम से कीमत की पुष्टि करें।' if hi else 'Abhi is request ki confirmed price available nahi hai. Aage badhne se pehle business ya concerned team se current quote confirm karein.')
    if intent=='price' and plan.price:
        return f'दी गई कीमत {plan.price} है। आगे बढ़ने से पहले मौजूदा शर्तों की पुष्टि करें।' if hi else f'Di gayi price {plan.price} hai. Aage badhne se pehle current terms confirm kar lein.'
    if kind(t) in {'perf_dip','perf_spike','seasonal_perf_dip'} and ('1) Check' in body):
        core,_=localize(l,c,m,t,u,plan,plan.hook+' '+plan.value,[])
        checks={'dentists':('क्लिनिक का समय और संपर्क','इलाज और अपॉइंटमेंट की जानकारी','clinic hours aur contact details','treatment aur appointment details'),'salons':('सैलून का समय और बुकिंग लिंक','सेवा सूची और स्टाइलिस्ट की उपलब्धता','salon hours aur booking link','service menu aur stylist availability'),'restaurants':('खुलने का समय और ऑर्डर लिंक','मेनू, फ़ोटो और डिलीवरी जानकारी','opening hours aur ordering links','menu, photos aur delivery details'),'gyms':('क्लास का समय और पूछताछ लिंक','ट्रायल और सदस्यता की जानकारी','class timetable aur enquiry link','trial aur membership details'),'pharmacies':('स्टोर का समय और संपर्क','सत्यापित स्टोर सेवाएँ और डिलीवरी जानकारी','store hours aur contact','verified services aur delivery details')}
        a,b,x,y=checks[c['slug']]
        steps=f'1) {a} जाँचें। 2) {b} देखें। 3) अगले सात दिनों का वही आँकड़ा पिछले सात दिनों से मिलाएँ। यह गिरावट या बदलाव का पक्का कारण नहीं है।' if hi else f'1) {x} check karein. 2) {y} review karein. 3) Agle 7 din ka wahi metric pichhle 7 din se compare karein. Ye change ka confirmed reason nahi hai.'
        if m['identity'].get('verified') is False: steps+= ' पहले Google प्रोफ़ाइल का सत्यापन करें।' if hi else ' Pehle Google profile verification karein.'
        return (core+' '+steps) if intent=='question' else steps
    if u and ('no booking' in body or 'no medicine' in body or 'must confirm' in body):
        if 'no medicine' in body: return 'मौजूदा प्रिस्क्रिप्शन, मात्रा और उपलब्धता फार्मेसी से पक्की करें। कोई दवा आरक्षित या भेजी नहीं गई है।' if hi else 'Maujooda prescription, quantity aur availability pharmacy se confirm karein. Koi medicine reserve ya dispatch nahi hui hai.'
        match=re.search(r'\((.*?) were the listed options\)',body); slots=match.group(1) if match else ''
        return ('अपना पसंदीदा समय बताइए'+(f' (दिए गए विकल्प: {slots})' if slots else '')+'। व्यवसाय से उपलब्धता की पुष्टि ज़रूरी है; अभी बुकिंग नहीं हुई है।') if hi else ('Apna preferred time batayein'+(f' (diye gaye options: {slots})' if slots else '')+'. Business ko availability confirm karni hogi; abhi booking nahi hui hai.')
    if intent=='hostile': return 'क्षमा करें, मैं इस प्रस्ताव पर ज़ोर नहीं दूँगा।' if hi else 'Maaf kijiye, main is proposal ke liye dobara pressure nahi banaunga.'
    return ('यह जानकारी उपलब्ध संदर्भ के अनुसार है: ' if hi else 'Available context ke mutabik: ')+body
