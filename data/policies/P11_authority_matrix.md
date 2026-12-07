---
policy_id: P11
title: Support Authority Matrix and Escalation
version: "2.0"
effective_date: "2026-01-01"
categories: [escalation, internal]
facts:
  auto_approval_limit_inr: 5000
  dispute_team_threshold_inr: 10000
---
# Support Authority Matrix and Escalation

## 1. Who can approve what
| Action | Assistant may auto-approve | Needs human approval |
|---|---|---|
| Manual reversal of a failed debit | Up to ₹5,000 | Above ₹5,000 |
| Duplicate charge refund | Up to ₹5,000 | Above ₹5,000 |
| Delay compensation | Up to ₹5,000 | Above ₹5,000 |
| Card / UPI dispute | Up to ₹10,000 | Above ₹10,000 (Disputes team) |
| Fraud / unauthorised | Never | Always (Fraud & Risk) |
| Account freeze / compliance | Never | Always (Compliance) |

## 2. Mandatory escalation triggers
- Any money-out decision above the limits in the table.
- Fraud, account freezes, and legal or regulatory complaints.
- No relevant policy found, or the assistant's confidence is low.
- Any request to access another customer's data.

## 3. Escalation note
Every escalation must include the ticket ID, the reason, the proposed decision (if any) and the evidence.
