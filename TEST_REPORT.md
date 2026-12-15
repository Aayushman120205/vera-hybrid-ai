# Vera 4.0 — actual test report

**Scope:** previous Vera 3.0 archive and official challenge archive already available in this conversation (not the differently numbered filenames in the latest prompt). Independently extracted and reproduced V3; upgraded a separate copy. No credentials for real model or official judge, and no public hosting/Docker infrastructure. No official score or Rank 1 claim.

## Measured comparison
| Metric | V3 reproduced | V4 deterministic | V4 mocked hybrid |
|---|---:|---:|---:|
| Existing regression tests | 306 | 306 retained | included |
| Total executed suite | 306 | 416 (combined) | included |
| Observed trigger types implemented | 26 | 26 | 26 |
| Static canonical non-empty | 18/30 | 18/30 | standalone remains deterministic |
| Live eligible / 100 | 41 | 39 | 39 |
| Live canonical | 17/30 | 16/30 | same eligibility |
| Live customer-facing | 4 | 4 | 4 (deterministic) |
| New targeted intent set | 8/20 | 20/20 | not a real semantic accuracy test |
| Unexpected composition errors | 0 | 0 | none observed in local protocol |
| Adaptive synthetic checks inherited | 55/55 | 55/55 | additional revision/consent race checks |

Test runner completed **416/416** in final execution (110 added tests). Statement coverage 907/955 = 94.97%, displayed as 95%. Existing 306 tests retained, except metadata version assertion updated and two research API fixture paths use an explicitly dated synthetic April publication to preserve the test's original research handoff/injection intent. New tests separately assert suppression of the untouched official October research fixture. All 16 official source files checked byte-identical. Dataset regenerated (5 category, 50 merchant, 200 customer, 100 trigger, 30 canonical). No official data or scoring changes.

## Local benchmarks
| Metric | V3 mean / p95 (ms) | V4 mean / p95 (ms) |
|---|---:|---:|
| Direct composition | 0.103 / 0.189 | 0.095 / 0.382 |
| Context engine ingestion | 1.435 / 2.407 | 1.505 / 2.914 |
| Engine tick | 4.074 / 11.463 | 3.941 / 12.975 |

Full 13-tick async protocol (255 warmup + 100 triggers, 60 simulated minutes): deterministic p95 25.255 ms; mock hybrid p95 70.68 ms. Mock calls 38, changed merchant surfaces 35/39, mock hybrid replies 3. All 39 unique eligible actions, no duplicate trigger IDs, valid template round trips. These are not real provider latency/cost measurements. Real provider calls 0; no provider cost estimate. 100/100 concurrent ASGI health/tick calls, p95 94.276 ms (coverage-instrumented local benchmark). All six localhost HTTP routes passed; mocked hybrid ASGI HTTP contract test passed. Public latency unverified.

## Quality assessment (qualitative, not official)
Specificity: exact deterministic facts maintained; model cannot invent numeric claims or metric substitutions. Category fit: preserved five category plans and language; broader free-form tone still constrained. Merchant fit: context facts and semantic topic routing, but no independent proof of better relevance. Trigger relevance: added publication-time validation (two additional correct live suppressions). Engagement: model selects natural surface/CTA/bridge and safe topic; actual model output quality unknown. No official scores, adaptive bonus or replay bonus claimed. The 20 new targeted intent cases are development regressions, not held-out NLP benchmarks. No universal hallucination rate is claimed; controlled facts and known adversarial output tests are verified.

## Reports
- `reports/v3_reproduced.json`, `v3_regression.txt`: actual prior archive results.
- `reports/evaluation.json`, `trigger_coverage.csv`: all triggers and canonical records, reasons and latency.
- `reports/hybrid_mock.json`, `hybrid_before_after.md`: 39 actual paired deterministic vs scripted model outputs (35 changed), five-turn replay and counters.
- `reports/v4_intent_comparison.json`: 20 targeted cases, V3 vs V4.
- `reports/test_results.txt`, `code_coverage.txt`, `http_smoke.txt`, `http_benchmark.json`: execution outputs.
- `reports/provider_probe.txt`, `official_judge_attempt.txt`: no credentials; no actual model response/official score.
- `reports/official_integrity.json`: 16 original files identical; `dataset_run.txt`: generated data counts.

## Remaining blockers and limitations
- Static 18/30 non-empty; twelve correctly suppressed cases and ambiguous format, see SUBMISSION_BLOCKERS.md. Live 39 vs 41 because future-dated research/compliance was previously sent. No recipient changes or invented data.
- Hybrid real-model success, quality, token cost and network latency unverified. Actual model names must be chosen by user; adapters tested with mock HTTP responses. Guarded surface planning and typed topic routing deliberately do not support arbitrary free-form factual generation or unrestricted tools; customer-facing messages remain deterministic; arbitrary multilingual translation and universal factual validation are incomplete. Unknown triggers suppressed. Provider costs and official scores not estimated.
- No hosted deployment, no clean Docker image build, no official replay or hidden adaptation evaluation. Local full protocol is not official scoring.
- Production security not fully hardened: synthetic challenge unauthenticated interface, no general PII detection, external provider retention policies not verified. No external action execution.

**Verdict:** implemented and locally tested hybrid-capable prototype/submission candidate; not fully competition-certified or production-ready for real customer data. Run authorized real-provider probe, judge, public smoke test, and resolve static format before submitting.
