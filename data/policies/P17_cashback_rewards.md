---
policy_id: P17
title: Cashback and Rewards
version: "2.1"
effective_date: "2026-05-01"
categories: [cashback]
facts:
  cashback_credit_days: 3
---
# Cashback and Rewards

## 1. Credit timeline
Cashback for an eligible offer is credited within **3 days** of a successful transaction.

## 2. What the support agent should do
- **Within 3 days:** decision `WAIT_FOR_CASHBACK`. Tell the customer the expected credit date.
- **After 3 days and not credited:** decision `RAISE_CASHBACK_TICKET` with the Rewards team.
- Cashback is promotional and cannot be converted to a refund.
