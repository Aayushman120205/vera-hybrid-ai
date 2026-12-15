# Vera 4.0 — Guarded hybrid merchant assistant

FastAPI bot for the magicpin AI Challenge. Supports the four context layers, 26 observed trigger types, scoped consent, simulated-time eligibility, adaptive context updates, and immediate grounded drafts/checklists. Default deterministic mode needs no model credentials. Hybrid mode uses a commercial LLM to select evidence order, engagement framing, surface layout, and safe informational reply topics; factual text, sender, consent and action permissions stay under application control. Customer messages remain deterministic to minimize privacy exposure.

```bash
python -m venv .venv
# Activate for your OS, then:
pip install -r requirements.txt
uvicorn bot:app --host 0.0.0.0 --port 8000 --workers 1
python -m unittest discover -s tests -v
python scripts/evaluate.py
python scripts/evaluate_hybrid.py
```

For hybrid mode, set `AI_MODE=hybrid`, `LLM_PROVIDER` (`gemini`, `openai`, `anthropic`, `deepseek`), `LLM_MODEL` (a model ID available to your account), and `LLM_API_KEY` in the process environment. Set actual team metadata separately. Run `python scripts/probe_provider.py` for a synthetic provider probe. Failure automatically falls back to deterministic behavior. See DEPLOYMENT.md for Render and Docker instructions.

The five required routes plus optional `/v1/teardown` are implemented. `composer.compose(category, merchant, trigger, customer=None)` remains deterministic and key-free. SQLite state uses one worker; teardown clears state and model cache. The synthetic challenge API is unauthenticated; do not use it for real customer data.

**Measured:** 416 tests passed; 95% rounded statement coverage; 39/100 live eligible triggers, 18/30 static messages, 55/55 inherited adaptive tests. Mocked hybrid exercised 39 live sends and changed 35 merchant message surfaces. No real LLM or official judge score was obtained: credentials unavailable. Twelve static non-sends remain unresolved under the official JSONL format; see SUBMISSION_BLOCKERS.md. Hybrid is a constrained model planner, not unrestricted generation; independent quality gains are unverified. Public deployment and Docker build remain unverified.
