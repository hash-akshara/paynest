---
policy_id: P01
title: Failed Transactions and Auto-Reversal
version: "3.2"
effective_date: "2026-07-01"
categories: [failed_debit]
facts:
  reversal_tat_days: {UPI: 1, IMPS: 1, CARD: 5, NETBANKING: 3, WALLET: 1}
  compensation_per_day_inr: 100
---
# Failed Transactions and Auto-Reversal

## 1. Scope
This policy covers transactions where the customer's account was **debited but the transaction failed**
(the merchant or beneficiary did not receive the money). It applies to UPI, IMPS, card, net banking and
wallet payments made through PayNest.

## 2. Auto-reversal turnaround time (TAT)
When a debit is confirmed but the transaction status is FAILED, the money is reversed automatically to the
source account. The reversal must complete within the turnaround time below, counted from the transaction
date (T).

| Payment rail | Auto-reversal TAT | Compensation if late |
|---|---|---|
| UPI | T+1 day | ₹100 per day of delay |
| IMPS | T+1 day | ₹100 per day of delay |
| Card | T+5 days | ₹100 per day of delay |
| Net banking | T+3 days | ₹100 per day of delay |
| Wallet | T+1 day | Not applicable |

## 3. What the support agent should do
- **Within the TAT:** tell the customer the reversal is automatic and give the expected date (transaction date + TAT). Do not raise a manual request.
- **Past the TAT and not reversed:** initiate a manual reversal request (decision `INITIATE_REVERSAL`) and inform the customer that delay compensation applies as per policy P10.
- **Already reversed:** share the reversal date and reference number (decision `ALREADY_REVERSED`).
- **Transaction shows SUCCESS:** the money reached the merchant. Ask the customer to contact the merchant with the transaction reference (decision `TXN_SUCCESSFUL`).
- **Transaction cannot be found:** ask for the transaction ID, date and amount (decision `REQUEST_MORE_INFO`). Never guess.

## 4. Approval limits
Manual reversals above the auto-approval limit in policy P11 (₹5,000) must be approved by a human agent.

## 5. Common failure codes
| Code | Meaning | Customer debited? |
|---|---|---|
| U30 | Debit success, credit to beneficiary failed | Yes |
| U69 | Transaction timed out after debit | Yes |
| Z9 | Insufficient funds | No |
| 91 | Card issuer unavailable after authorisation | Yes |
| BT | Bank technical decline before debit | No |

If the failure code shows the customer was **not** debited, explain that no money left the account.
