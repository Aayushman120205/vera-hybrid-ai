# Requirement traceability — V3 foundation and V4 additions

| Requirement | Implementation | Verification / status |
|---|---|---|
| Four context types and version replacement | bot.Engine.push, contexts_for | existing version/concurrency tests; 355 context ingestion |
| 26 observed trigger kinds | composer.KINDS and merchant/customer plans | 100 dataset cases; coverage CSV |
| Exact composition schema | composer.compose_with_plan | dataset tests, static JSONL |
| Customer consent, scope, ownership, opt-out | composer.eligible_customer, bot.reply/tick | consent tests, 5 adaptive customer cases |
| Calendar and expiry | temporal.py, composer.validate | date boundary tests, invalid recall and festival |
| Evidence and offer accuracy | composer.py, active_offer | performance and offer update tests; no general semantic validator |
| Language | language.py, composer.lang | 65 localized seed and category cases; partial arbitrary translation |
| Engagement, CTA, category | composer plans and candidate scoring | manual paired examples; official score unavailable |
| Multi-turn handoff | conversation.response_for, intent.classify | 36 intent cases and existing/new replays |
| Auto-replies | intent.classify, bot.reply | automated reply tests; small precision set |
| Session handling | bot.reply | inbound reopen and stale turn tests; no actual WhatsApp delivery |
| Templates | templates.py | round-trip tests; mock parameters only |
| Deduplication, persistence, max actions | bot.Engine, storage.py | concurrent tick, action cap, restart tests |
| HTTP status, payload cap, health/metadata | bot.py | API tests and real localhost smoke |
| Adaptive unseen contexts | tests/test_rank1.py | 25+10+15+5 synthetic tests, all pass |
| 60-minute simulation | scripts/evaluate.py | 13 five-minute ticks, not official hosted replay |
| Teardown | storage.clear, Engine.teardown | API and storage regression tests |
| 30 static canonical records | scripts/evaluate.py | 18 messages, 12 explicit suppressions; unresolved official format |
| Official judge | untouched official/judge_simulator.py | attempted, blocked by missing key |
| Security and public deployment | SECURITY.md, render.yaml, Dockerfile | local tests; public deploy and Docker build not run |

## Vera 4.0 additions
| Requirement | Implementation | Executed verification / limitation |
|---|---|---|
| Four LLM providers, configurable mode/model/key | ai/config.py, ai/providers.py | mock HTTP transport tests for all four, missing-key fallback; real credentials unavailable |
| Semantic reasoning and natural realization | ai/planner.py, prompts/ | exact evidence slot, surface and topic tests; constrained, not arbitrary prose |
| Structured outputs and anti-hallucination | ai/planner.valid_proactive/valid_reply | adversarial invalid fields, labels, evidence, slot and intent tests; model cannot author facts |
| Async deadline, retry, cache, circuit breaker | ai/runtime.py | timeout/cancel/cache/circuit/retry/parallelism tests |
| Atomic hybrid context handling | bot.hybrid_tick, hybrid_reply, Engine.preview/commit_preview | concurrent ticks, version updates, consent withdrawal, teardown/new-session race tests |
| Scoped opt-outs and negation | intent.py, bot.py | 20 targeted cases; scoped opt-out test; model cannot override |
| Semantic topic and action safety | conversation.py, ai/planner.py | indirect budget routing, explicit accept, invalid model acceptance, 5-turn mock replay |
| Future publication guard | temporal.digest_timing_reason | official future reference + synthetic date/time tests; static remains clock-independent |
| 60-minute protocol comparison | scripts/evaluate_hybrid.py | 13 ticks after 255-context warmup, 39 eligible messages both modes, 39 paired examples; model double only |
| Official scoring | scripts/run_judge.py, untouched judge | attempted, blocked by absent key; no official rubric or bonuses |
| Deployment | Dockerfile/.dockerignore, render.yaml, DEPLOYMENT.md | all six localhost routes passed; in-process mocked hybrid HTTP; public/Docker unverified |
