"""Bounded environment configuration. No credentials are stored in reports."""
import os, re
from dataclasses import dataclass, field

def bounded(name, default, low, high, cast=float):
    try: return max(low,min(high,cast(os.getenv(name,str(default)))))
    except (TypeError,ValueError): return default

def flag(name,default=False): return os.getenv(name,'true' if default else 'false').lower() in {'1','true','yes'}

@dataclass(frozen=True)
class Config:
    mode:str='deterministic'
    provider:str='gemini'
    model:str=''
    key:str=field(default='',repr=False)
    timeout:float=8
    retries:int=1
    tokens:int=700
    concurrency:int=5
    temperature:float=.3
    cache:bool=True
    deadline:float=18
    @classmethod
    def from_env(cls):
        return cls(os.getenv('AI_MODE','deterministic').lower(),os.getenv('LLM_PROVIDER','gemini').lower(),os.getenv('LLM_MODEL',''),os.getenv('LLM_API_KEY',''),bounded('LLM_TIMEOUT_SECONDS',8,.1,12),bounded('LLM_MAX_RETRIES',1,0,2,int),bounded('LLM_MAX_OUTPUT_TOKENS',700,100,2000,int),bounded('LLM_MAX_CONCURRENT_REQUESTS',5,1,10,int),bounded('LLM_TEMPERATURE',.3,0,1),flag('LLM_CACHE_ENABLED',True),bounded('LLM_ENDPOINT_DEADLINE_SECONDS',18,.1,22))
    @property
    def enabled(self):
        return self.mode in {'hybrid','llm_evaluation'} and self.provider in {'gemini','openai','anthropic','deepseek'} and bool(self.key.strip()) and bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,149}',self.model))
