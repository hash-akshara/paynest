---
policy_id: P08
title: Pending Transactions
version: "1.3"
effective_date: "2026-02-15"
categories: [pending]
facts:
  pending_resolution_hours: 48
---
# Pending Transactions

## 1. Why transactions stay pending
A PENDING status means PayNest is waiting for a final response from the bank or network. Most pending
transactions resolve to SUCCESS or FAILED (with automatic reversal) within **48 hours**.

## 2. What the support agent should do
- **Pending for up to 48 hours:** decision `WAIT_PENDING`. Tell the customer the final status will be updated within 48 hours of the transaction time, and that no action is needed.
- **Pending for more than 48 hours:** decision `ESCALATE` to the Payments Operations team for a manual status check. Do not promise a refund.
