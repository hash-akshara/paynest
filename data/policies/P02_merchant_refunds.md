---
policy_id: P02
title: Merchant Refunds and Refund Status
version: "2.4"
effective_date: "2026-04-15"
categories: [refund_status]
facts:
  refund_credit_days: {UPI: 3, WALLET: 3, CARD: 7, NETBANKING: 7}
---
# Merchant Refunds and Refund Status

## 1. Scope
Covers refunds **initiated by a merchant** (for example a cancelled order or returned item) on a transaction
that originally succeeded. Failed transactions are covered by P01, not this policy.

## 2. Refund credit timelines
Once the merchant initiates a refund, the credit reaches the customer's source account within:

| Original payment rail | Refund credit timeline |
|---|---|
| UPI | 3 business days |
| Wallet | 3 business days |
| Card | 7 business days |
| Net banking | 7 business days |

For simplicity the support assistant counts calendar days from the refund initiation date.

## 3. What the support agent should do
- **Refund initiated and still within the timeline:** decision `REFUND_IN_PROGRESS`. Share the refund initiation date and the expected credit date.
- **Refund initiated but past the timeline:** decision `REFUND_TRACE_RAISED`. Raise a refund trace with the merchant's acquiring bank and share the refund reference (ARN/RRN).
- **No refund recorded from the merchant:** decision `CONTACT_MERCHANT`. PayNest cannot refund on the merchant's behalf; the customer should contact the merchant. If the merchant does not respond within 7 days the customer may raise a dispute (P04).

## 4. Notes
Refund traces do not need monetary approval because PayNest is not paying out of its own funds.
