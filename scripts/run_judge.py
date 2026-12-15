"""Configure original judge in memory; never edit official scoring or save keys."""
import os,sys,importlib.util
from pathlib import Path
p=Path(__file__).resolve().parents[1]/'official'/'judge_simulator.py'
spec=importlib.util.spec_from_file_location('official_judge',p);judge=importlib.util.module_from_spec(spec);sys.modules[spec.name]=judge;spec.loader.exec_module(judge)
judge.BOT_URL=os.getenv('JUDGE_BOT_URL','http://127.0.0.1:8000')
judge.LLM_PROVIDER=os.getenv('JUDGE_LLM_PROVIDER',judge.LLM_PROVIDER)
judge.LLM_API_KEY=os.getenv('JUDGE_LLM_API_KEY','')
judge.LLM_MODEL=os.getenv('JUDGE_LLM_MODEL','')
judge.main()
