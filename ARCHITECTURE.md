# Architecture — Vera 4.0

```text
Judge HTTP request
  -> FastAPI transport / schema / simulated clock
  -> deterministic context resolver and eligibility, consent, priority gates
  -> versioned state snapshot + deterministic message/turn preview
  -> (merchant only, if explicitly enabled) bounded async LLM semantic planner
     -> selected evidence blocks, safe bridge, CTA, surface layout
     -> informational intent and topic routing (budget, hours, evidence, steps, cause, clarification)
  -> structured plan validator / exact factual slot rendering / vocabulary and repeat checks
  -> atomic revision comparison / SQLite commit
  -> official API response
       (provider failure, invalid output, deadline, concurrent state change -> deterministic fallback)
```

## Implementation
- `bot.py`: official endpoints; state isolation, context version replacement, simulated time, action limits, deduplication, persistent opt-outs; copy-on-write hybrid transactions. Provider requests happen outside the state lock. If context/turn state changes while generation is pending, discard the preview and re-run deterministic policy on latest state; teardown also invalidates old sessions.
- `composer.py`, `temporal.py`, `language.py`: evidence-to-plan routing, date guards, category vocabularies, English/Hindi/Hinglish templates, deterministic standalone composition.
- `intent.py`, `conversation.py`: explicit intent/negation and scoped opt-out; state-aware action handoff and informational handlers. Existing deliverable generators remain deterministic. Model cannot accept, opt out, book, pay or publish on behalf of anyone.
- `ai/config.py`: bounded config, default deterministic. `ai/providers.py`: async HTTP adapters with fixed provider hosts, JSON parsing and usage counters. `ai/runtime.py`: overall per-request timeout, limited retries, bounded concurrency, circuit breaker, in-memory 256-entry validated plan cache, deadline and fallback metrics. No external non-LLM endpoints.
- `ai/planner.py`: compact evidence bundle; redaction of known business names, owner, locality/contact strings; semantic plan validation with exact evidence IDs. Model-authored layout uses only immutable slots/approved framing. It cannot introduce arbitrary facts or translated text. Replies use up to four recent redacted merchant messages; raw customer turns never reach model. Context fingerprint used in local cache scope.
- `prompts/`: versioned system, proactive and reply prompt contracts. Local deterministic realization validates facts by construction rather than trusting a model to fact-check arbitrary language. Structured output validation uses explicit typed checks rather than requiring another dependency.
- `storage.py`: single-worker SQLite; state commits transactional, teardown wipes test data. No background delivery.

## Tradeoffs
Constrained planning intentionally gives up unrestricted natural-language synthesis and arbitrary tool calling to avoid unverifiable claims. In Hindi/Hinglish the model can select a localized bridge and informational route, but core translation remains deterministic; coverage for other languages is incomplete. The model chooses the response topic, not external action. Merchant evidence may include synthetic business facts; redaction is not a general PII detection system. The prior deterministic eligibility and all 26 observed trigger types remain supported; unknown kinds are conservatively suppressed. Static `compose` never makes network calls or assumes a wall-clock date. Live simulation rejects future-dated published material. Official dataset inconsistencies and static suppression ambiguity remain.
