"""Fixed commercial LLM hosts; configurable model IDs; no arbitrary URL or tools."""
import json
import httpx

class ProviderError(Exception):
    def __init__(self,status=0): self.status=status; super().__init__('provider unavailable')

class Provider:
    def __init__(self,config,transport=None): self.config=config; self.transport=transport
    def request(self,system,data):
        c=self.config; user=json.dumps(data,ensure_ascii=False,separators=(',',':'))
        if c.provider=='gemini':
            return ('https://generativelanguage.googleapis.com/v1beta/models/'+c.model+':generateContent',{'x-goog-api-key':c.key},{'systemInstruction':{'parts':[{'text':system}]},'contents':[{'role':'user','parts':[{'text':user}]}],'generationConfig':{'responseMimeType':'application/json','maxOutputTokens':c.tokens,'temperature':c.temperature}})
        if c.provider=='anthropic':
            return ('https://api.anthropic.com/v1/messages',{'x-api-key':c.key,'anthropic-version':'2023-06-01'},{'model':c.model,'system':system,'messages':[{'role':'user','content':user}],'max_tokens':c.tokens,'temperature':c.temperature})
        url='https://api.openai.com/v1/chat/completions' if c.provider=='openai' else 'https://api.deepseek.com/chat/completions'
        return (url,{'Authorization':'Bearer '+c.key},{'model':c.model,'messages':[{'role':'system','content':system},{'role':'user','content':user}],'response_format':{'type':'json_object'},('max_completion_tokens' if c.provider=='openai' else 'max_tokens'):c.tokens,**({'temperature':c.temperature} if c.provider=='deepseek' else {})})
    def parse(self,d):
        if self.config.provider=='gemini':
            value=''.join(x.get('text','') for x in d['candidates'][0]['content']['parts'] if not x.get('thought')); u=d.get('usageMetadata',{}); counts=(u.get('promptTokenCount',0),u.get('candidatesTokenCount',0))
        elif self.config.provider=='anthropic':
            value=''.join(x['text'] for x in d['content'] if x.get('type')=='text'); u=d.get('usage',{}); counts=(u.get('input_tokens',0),u.get('output_tokens',0))
        else:
            value=d['choices'][0]['message']['content'];u=d.get('usage',{});counts=(u.get('prompt_tokens',0),u.get('completion_tokens',0))
        if not isinstance(value,str) or len(value)>16000: raise ValueError('invalid output')
        return json.loads(value),tuple(v if type(v) is int and v>=0 else 0 for v in counts)
    async def generate(self,system,data):
        url,headers,body=self.request(system,data)
        async with httpx.AsyncClient(timeout=self.config.timeout,transport=self.transport,follow_redirects=False,trust_env=False) as client:
            async with client.stream('POST',url,headers=headers,json=body) as r:
                if r.status_code!=200: raise ProviderError(r.status_code)
                chunks=bytearray()
                async for b in r.aiter_bytes():
                    chunks.extend(b)
                    if len(chunks)>256000: raise ValueError('oversized response')
        return self.parse(json.loads(chunks))
