"""Async model access with hard budgets, bounded cache, circuit breaker and metrics."""
import asyncio, hashlib,json,time,threading
from collections import OrderedDict,Counter
from pathlib import Path
from ai.config import Config
from ai.providers import Provider,ProviderError
ROOT=Path(__file__).resolve().parents[1]/'prompts'
SYSTEM=(ROOT/'system_prompt.txt').read_text()
TASKS={k:(ROOT/(k+'.txt')).read_text() for k in ('proactive','reply')}
class Runtime:
    def __init__(self,config=None,provider=None):
        self.config=config or Config.from_env();self.provider=provider or Provider(self.config);self.guard=threading.Lock();self.slots=threading.BoundedSemaphore(self.config.concurrency);self.cache=OrderedDict();self.stats=Counter();self.failures=0;self.open_until=0;self.epoch=0
    def clear(self):
        with self.guard: self.cache.clear();self.epoch+=1;self.stats.clear();self.failures=0;self.open_until=0
    def count(self,key):
        with self.guard:self.stats[key]+=1
    async def ask(self,task,data,validator,scope=""):
        if not self.config.enabled: return None
        system=SYSTEM+'\n'+TASKS[task];raw=json.dumps(data,ensure_ascii=False,sort_keys=True)
        if len(raw)>12000: self.count('oversized_input');return None
        key=hashlib.sha256((system+self.config.provider+self.config.model+scope+raw).encode()).hexdigest()
        with self.guard:
            epoch=self.epoch
            if key in self.cache and self.config.cache:
                cached=self.cache[key]
                if validator(cached):
                    self.cache.move_to_end(key);self.stats['cache_hits']+=1;return cached
                del self.cache[key]
            if time.monotonic()<self.open_until: self.stats['circuit_fallback']+=1;return None
        acquired=False
        try:
            async with asyncio.timeout(self.config.timeout):
                while not self.slots.acquire(blocking=False): await asyncio.sleep(.01)
                acquired=True
                for attempt in range(self.config.retries+1):
                    try:
                        self.count('calls'); result,tokens=await self.provider.generate(system,data)
                        with self.guard:
                            if epoch!=self.epoch:return None
                            self.stats['input_tokens']+=tokens[0];self.stats['output_tokens']+=tokens[1]
                        if not validator(result):self.count('invalid_output');return None
                        with self.guard:
                            if epoch!=self.epoch:return None
                            self.failures=0;self.open_until=0;self.stats['valid_plans']+=1
                            if self.config.cache:
                                self.cache[key]=result
                                while len(self.cache)>256:self.cache.popitem(last=False)
                        return result
                    except ProviderError as e:
                        if e.status not in (429,500,502,503,504) or attempt==self.config.retries:break
                    except (ValueError,TypeError,KeyError,IndexError,AttributeError): self.count('invalid_output');return None
                    except Exception:
                        if attempt==self.config.retries:break
                    await asyncio.sleep(.05*(attempt+1))
        except TimeoutError:self.count('timeouts')
        finally:
            if acquired:self.slots.release()
        with self.guard:
            if epoch==self.epoch:
                self.stats['provider_fallback']+=1;self.failures+=1
                if self.failures>=3:self.open_until=time.monotonic()+30
        return None
