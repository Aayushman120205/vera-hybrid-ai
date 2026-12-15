# Deployment — Vera 4.0

## 1. Local (deterministic default)
Use Python 3.11+ (3.13.5 configured in Render). Extract the ZIP, open the repository root in a terminal, then:

```bash
python -m venv .venv
source .venv/bin/activate  # macOS/Linux; Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn bot:app --host 0.0.0.0 --port 8000 --workers 1
```

Visit `http://127.0.0.1:8000/docs`. In a separate terminal:

```bash
python -m unittest discover -s tests -v
python scripts/evaluate.py
python scripts/evaluate_hybrid.py
BASE_URL=http://127.0.0.1:8000 python scripts/smoke_http.py
```

Smoke test mutates and tears down state: only run against a dedicated test instance.

## 2. Enable hybrid (optional paid API calls)
Set process environment variables before restarting the server. `.env.example` is a reference; the app does not load `.env` automatically.

| Variable | Value |
|---|---|
| AI_MODE | hybrid (or deterministic, or llm_evaluation) |
| LLM_PROVIDER | gemini / openai / anthropic / deepseek |
| LLM_MODEL | exact available bare model ID from your chosen provider |
| LLM_API_KEY | your own runtime API key, stored as a secret |
| LLM_TIMEOUT_SECONDS | 8 |
| LLM_MAX_RETRIES | 1 |
| LLM_MAX_CONCURRENT_REQUESTS | 5 |
| LLM_MAX_OUTPUT_TOKENS | 700 |
| LLM_ENDPOINT_DEADLINE_SECONDS | 18 |
| LLM_CACHE_ENABLED | true |

Examples use environment variables, not committed credentials. On macOS/Linux `export AI_MODE=hybrid`; on PowerShell `$env:AI_MODE='hybrid'`. Enter the model ID and secret via your host's secure settings. Run `python scripts/probe_provider.py` for one synthetic test; `python scripts/evaluate_hybrid.py --real` for an explicitly authorized potentially billable evaluation. Adapter protocols were mocked locally, not validated with real providers. Fallback cannot be disabled: a safety requirement. No model name is assumed available. OpenAI Chat Completions, Gemini GenerateContent, Anthropic Messages, and DeepSeek chat API are the implemented transports; model-specific incompatibility causes fallback.

## 3. GitHub and Render
Push extracted repository to a private GitHub repository. Do not commit `.env`, populated secrets, customer data or SQLite state. On Render: create Web Service or Blueprint from repository, Python runtime, root directory containing `bot.py`.

- Build: `pip install -r requirements.txt`
- Start: `uvicorn bot:app --host 0.0.0.0 --port $PORT --workers 1`
- Health path: `/v1/healthz`
- Enter `TEAM_NAME`, comma-separated `TEAM_MEMBERS`, `CONTACT_EMAIL`, `SUBMITTED_AT` (actual details only).
- Set hybrid secrets if desired. Default mode deterministic. Free hosting is for development; use continuously available compute for official judging if cold starts could exceed the 30s limit. Single worker avoids split state.

When Render supplies an actual base URL, verify `/v1/healthz` and `/v1/metadata`, then `BASE_URL=<actual-url> python scripts/smoke_http.py` on a dedicated test deployment. Submit only the real base URL. Public deployment has not been performed.

## 4. Docker alternative

```bash
docker build -t vera-hybrid .
# Copy .env.example to .env and fill only needed values, then:
docker run --rm -p 8000:8000 --env-file .env vera-hybrid
```

Docker is not available in the local verification container; image build remains unverified. Dockerfile and .dockerignore include the new packages and prompts.

## 5. Official judge credentials are separate
The untouched official simulator is configured at runtime by `scripts/run_judge.py` using `JUDGE_BOT_URL`, `JUDGE_LLM_PROVIDER`, `JUDGE_LLM_MODEL`, `JUDGE_LLM_API_KEY`. Run `python scripts/run_judge.py` with your authorized scoring credentials. The archived simulator uses its own wall clock and predated fixtures; coordinate the official simulated clock with the organizer rather than altering scoring or dates. The actual local evaluation uses April 26, 2026 (13 ticks spanning 60 minutes). Missing judge credentials blocked the official score. The local harness is not the official judge or hidden replay.

## 6. Submission and cleanup
Clarify static suppression format before submitting `submission.jsonl`: it contains 30 IDs, 18 non-empty messages and 12 explicit non-sends. Never fabricate consent or facts to fill them. `reports/canonical_eligible.jsonl` is the eligible subset, not an official replacement. Call `/v1/teardown` after testing; remove optional private DB file after stopping the service. Do not send real customer data to this synthetic, unauthenticated challenge API.
