"""Simulator template slots; first message separates opening, evidence and CTA."""
import re

def template_for(message,plan):
    body=message['body']; role='customer' if message['send_as']=='merchant_on_behalf' else 'merchant'
    # Split only at existing spaces, so rendering reproduces the exact selected text.
    start=re.search(r', ',body) or re.search(r'\. ',body)
    first=start.end()-1 if start else body.find(' ')
    last=body.rfind(' ',0,body.rfind('?')) if '?' in body else -1
    # Prefer a full final question (sentence boundary), not one isolated word.
    question=body.rfind('. ',0,len(body)-1)
    if question>first: last=question+1
    if first>0 and last>first and last<len(body)-1:
        return 'vera_'+role+'_three_part_v3',[body[:first],body[first+1:last],body[last+1:]]
    if first>0: return 'vera_'+role+'_two_part_v3',[body[:first],body[first+1:]]
    return 'vera_'+role+'_short_v3',[body]

def render(params): return ' '.join(params)
