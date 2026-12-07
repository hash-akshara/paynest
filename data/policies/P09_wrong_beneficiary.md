---
policy_id: P09
title: Transfers to the Wrong Beneficiary
version: "1.1"
effective_date: "2026-06-01"
categories: [wrong_beneficiary]
facts:
  priority_ops_threshold_inr: 25000
---
# Transfers to the Wrong Beneficiary

## 1. Principle
A successful transfer to a wrong UPI ID, account number or mobile number was **authorised by the customer**.
PayNest cannot reverse it without the beneficiary's consent.

## 2. What the support agent should do
- Decision `RAISE_BENEFICIARY_REQUEST`: raise a recovery request with the beneficiary's bank. Be clear that recovery depends on the beneficiary's consent and is **not guaranteed**. Never promise a refund.
- Requests above **₹25,000** must be escalated to Payments Operations for priority handling.
- Advise the customer to also file a complaint with their own bank and keep the transaction reference.
