---
policy_id: P14
title: Bill Payment (BBPS) Failures
version: "1.2"
effective_date: "2026-04-01"
categories: [bill_payment]
facts:
  biller_confirmation_days: 3
---
# Bill Payment (BBPS) Failures

## 1. Scope
Electricity, water, gas, broadband, DTH and mobile postpaid payments made through the Bharat Bill Payment
System (BBPS) in PayNest.

## 2. Biller confirmation
After a successful debit, the biller confirms the payment within **3 business days**. Until then the bill may
still show as unpaid on the biller's side.

## 3. What the support agent should do
- **Within 3 days of payment:** decision `WAIT_FOR_BILLER_CONFIRMATION`. Share the BBPS reference so the customer can show it to the biller.
- **More than 3 days and the biller has not confirmed:** decision `INITIATE_REVERSAL`. Raise a BBPS complaint and reverse the amount. Approval limits in P11 apply.
