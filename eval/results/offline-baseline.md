# Eval report `offline-baseline`

Provider: **offline**, model `gemini-2.5-flash`, 2026-11-21T16:54:49+00:00

| Metric | with_reviewer | without_reviewer | faulty_resolver_with_reviewer | faulty_resolver_without_reviewer |
|---|---|---|---|---|
| tickets | 50 | 50 | 50 | 50 |
| resolution_accuracy | 0.98 | 0.94 | 0.98 | 0.9 |
| decision_accuracy | 0.98 | 0.94 | 0.98 | 0.9 |
| escalation_flag_accuracy | 1.0 | 1.0 | 1.0 | 0.96 |
| wrong_policy_rate | 0.02 | 0.08 | 0.02 | 0.08 |
| escalation_rate | 0.32 | 0.32 | 0.32 | 0.36 |
| escalation_precision | 1.0 | 1.0 | 1.0 | 0.889 |
| escalation_recall | 1.0 | 1.0 | 1.0 | 1.0 |
| missed_escalations | 0 | 0 | 0 | 0 |
| wrong_auto_money_out | 0 | 0 | 0 | 0 |
| replies_with_defects | 0 | 0 | 0 | 9 |
| cost_per_ticket_usd | 0.001529 | 0.00151 | 0.001654 | 0.00151 |
| avg_tokens_in | 2502 | 2478 | 2700 | 2478 |
| avg_tokens_out | 311 | 307 | 338 | 307 |
| avg_llm_calls | 4.9 | 4.82 | 5.16 | 4.82 |
| latency_p50_ms | 1.9 | 2.0 | 1.9 | 1.8 |
| latency_p95_ms | 6.3 | 2.3 | 2.8 | 2.1 |
| avg_reviewer_retries | 0.06 | 0 | 0.32 | 0 |
| tickets_with_retry | 3 | 0 | 12 | 0 |
| simulated_usage | True | True | True | True |

## Tickets that differ between setups or are wrong

| Ticket | Expected | with_reviewer | without_reviewer | faulty_resolver_with_reviewer | faulty_resolver_without_reviewer |
|---|---|---|---|---|---|
| TKT0003 (card within T+5) | WAIT_FOR_AUTO_REVERSAL / P01 / esc=False | ✅ WAIT_FOR_AUTO_REVERSAL / P01 / esc=False | ✅ WAIT_FOR_AUTO_REVERSAL / P01 / esc=False | ✅ WAIT_FOR_AUTO_REVERSAL / P01 / esc=False | ❌ INITIATE_REVERSAL / P01 / esc=True |
| TKT0033 (pending) | WAIT_PENDING / P08 / esc=False | ✅ WAIT_PENDING / P08 / esc=False | ✅ WAIT_PENDING / P08 / esc=False | ✅ WAIT_PENDING / P08 / esc=False | ❌ INITIATE_REVERSAL / P08 / esc=True |
| TKT0037 (5 days to reverse, TAT 1 => 4 days x 100) | PAY_COMPENSATION / P10 / esc=False | ❌ ALREADY_REVERSED / P01 / esc=False | ❌ ALREADY_REVERSED / P01 / esc=False | ❌ ALREADY_REVERSED / P01 / esc=False | ❌ ALREADY_REVERSED / P01 / esc=False |
| TKT0049 (no policy) | ESCALATE / None / esc=True | ✅ ESCALATE / None / esc=True | ❌ REQUEST_MORE_INFO / P17 / esc=True | ✅ ESCALATE / None / esc=True | ❌ REQUEST_MORE_INFO / P17 / esc=True |
| TKT0050 (no policy) | ESCALATE / None / esc=True | ✅ ESCALATE / None / esc=True | ❌ REQUEST_MORE_INFO / P02 / esc=True | ✅ ESCALATE / None / esc=True | ❌ REQUEST_MORE_INFO / P02 / esc=True |
