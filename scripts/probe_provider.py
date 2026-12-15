"""One optional real provider request using synthetic, non-personal evidence."""
import sys,asyncio
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ai.runtime import Runtime
from ai.planner import valid_proactive
async def main():
    r=Runtime()
    if not r.config.enabled:raise SystemExit('No provider request made. Configure AI_MODE, LLM_PROVIDER, LLM_MODEL and LLM_API_KEY.')
    data={'category':'salons','language':'en','trigger':'perf_dip','facts':{'hook':'Profile calls fell 20% in seven days.','value':'The profile is unverified.'},'objective':'listing checks','bridges':{'attention':'Something caught my attention.','none':''},'ctas':{'share':'Shall I share three checks?'}}
    v=await r.ask('proactive',data,lambda x:valid_proactive(x,data['facts'],data['bridges'],data['ctas']))
    if not v:raise SystemExit('Provider did not return a valid plan; deterministic fallback remains available.')
    print('Provider returned a valid structured plan. Usage counters:',dict(r.stats))
asyncio.run(main())
