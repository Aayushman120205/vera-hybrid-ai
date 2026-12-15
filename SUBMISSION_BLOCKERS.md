# Static submission blockers
The official static contract requests 30 messages, while the live API permits no-send. No official suppression schema is defined. This package keeps all 30 IDs with explicit empty-body records for unsendable cases; `reports/canonical_eligible.jsonl` contains only the grounded static messages. **Confirm the format with the organizer; the static submission is not fully compliant until clarified.** No recipient is switched without authorization.
| ID | Suppression | Audit finding |
|---|---|---|
| T03 | `consent_scope_missing` | Promotional consent does not authorize appointment, recall or refill reminders. Payload is a placeholder, with no corresponding appointment or refill detail. |
| T04 | `consent_scope_missing` | Promotional consent does not authorize appointment, recall or refill reminders. Payload is a placeholder, with no corresponding appointment or refill detail. |
| T08 | `consent_scope_missing` | Promotional consent does not authorize appointment, recall or refill reminders. Payload is a placeholder, with no corresponding appointment or refill detail. |
| T10 | `competitor_evidence_missing` | No local named competitor or distance in merchant or trigger data. Category-wide competition evidence cannot identify an actual nearby opening. |
| T14 | `customer_not_lapsed` | Customer state is active or churned, not soft-lapsed. No valid trigger-specific lapse data. |
| T15 | `customer_not_lapsed` | Customer state is active or churned, not soft-lapsed. No valid trigger-specific lapse data. |
| T17 | `dormancy_not_established` | No last inbound date or confirmed dormant signal. Empty history does not establish inactivity. |
| T18 | `festival_outside_planning_window` | Explicit 188 days until Diwali, outside the category planning horizon; do not misrepresent it as timely. |
| T19 | `festival_evidence_missing` | No specific festival or date in the trigger; category seasonal beats are generic, not proof of an upcoming event. |
| T23 | `milestone_evidence_missing` | No review count, reached threshold or other milestone in the supplied merchant or trigger. |
| T25 | `no_observed_decline` | Latest supplied seven-day views and calls both increased; no decline observed. |
| T29 | `consent_scope_missing` | Promotional consent does not authorize appointment, recall or refill reminders. Payload is a placeholder, with no corresponding appointment or refill detail. |

Static and live are intentionally separate. T28 can be composed as a static recall draft using its November due date, but April live scheduling suppresses it because the recorded last service is in the future. No official data was changed. Vera 4.0 rejects two future-dated digest triggers in live April simulation, including canonical T30 (the circular is dated November 2026). Static composition is clock-independent and does not claim publication recency; its T30 draft is still present. The other future-dated digest is a noncanonical research trigger. The original data and judge remain byte-identical. No invented publication dates or recipient substitutions.
