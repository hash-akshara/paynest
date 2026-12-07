---
policy_id: P10
title: Compensation for Delayed Reversals
version: "2.2"
effective_date: "2026-07-01"
categories: [failed_debit]
facts:
  compensation_per_day_inr: 100
---
# Compensation for Delayed Reversals

## 1. Entitlement
If a failed transaction's reversal completes **after** the turnaround time in P01, the customer is entitled
to **₹100 for each day of delay** beyond the TAT. Wallet transactions are excluded.

## 2. Calculation
Days of delay = (reversal date − transaction date) − TAT days for the rail. If the reversal has not happened
yet, count up to today.

| Example | Rail | TAT | Reversed on | Delay | Compensation |
|---|---|---|---|---|---|
| Txn on 1 Nov | UPI | T+1 | 5 Nov | 3 days | ₹300 |
| Txn on 1 Nov | Card | T+5 | 8 Nov | 2 days | ₹200 |

## 3. What the support agent should do
Decision `PAY_COMPENSATION` when the customer asks about compensation and the reversal was late. State the
number of days and the amount. Compensation is credited within 5 business days. Compensation is a monetary
action and follows the approval limits in P11.
