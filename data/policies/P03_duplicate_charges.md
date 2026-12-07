---
policy_id: P03
title: Duplicate Charges
version: "1.6"
effective_date: "2026-02-01"
categories: [duplicate_charge]
facts:
  duplicate_window_minutes: 10
---
# Duplicate Charges

## 1. Definition
A charge is treated as a **duplicate** when two or more SUCCESS debits from the same customer to the same
merchant for the **same amount** occur within **10 minutes** of each other, and the customer received only
one order or service.

## 2. What the support agent should do
- **Duplicate confirmed by the rule above:** decision `REFUND_DUPLICATE`. Refund the extra charge(s) to the source account within 5 business days.
- **Charges differ in amount, merchant, or are more than 10 minutes apart:** decision `NO_DUPLICATE_FOUND`. Explain they look like separate purchases and ask the customer to check with the merchant.

## 3. Approval limits
Duplicate refunds are monetary actions. Refunds above ₹5,000 need human approval (see P11).
