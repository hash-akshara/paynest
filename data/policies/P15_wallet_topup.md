---
policy_id: P15
title: Wallet Top-up Failures
version: "1.5"
effective_date: "2026-03-10"
categories: [wallet_topup]
facts:
  topup_reversal_days: 5
---
# Wallet Top-up Failures

## 1. Scope
The customer's card or bank account was debited to add money to the PayNest wallet, but the wallet balance
did not increase.

## 2. What the support agent should do
- **Within 5 days of the top-up:** decision `WAIT_FOR_AUTO_REVERSAL`. The amount is reversed automatically to the source card or account within 5 days.
- **More than 5 days and not reversed:** decision `INITIATE_REVERSAL`. Raise a manual reversal. Approval limits in P11 apply.
- Do not credit the wallet manually; the money always goes back to the source.
