---
policy_id: P07
title: UPI and Transfer Limits
version: "3.0"
effective_date: "2026-03-01"
categories: [txn_limit]
facts:
  upi_per_txn_limit_inr: 100000
  upi_daily_limit_inr: 100000
  upi_daily_count: 20
  new_device_cooling_limit_inr: 5000
  new_device_cooling_hours: 24
---
# UPI and Transfer Limits

## 1. Limits
| Limit | Value |
|---|---|
| UPI per transaction | ₹1,00,000 |
| UPI per day | ₹1,00,000 |
| UPI transactions per day | 20 |
| New device / new UPI PIN, first 24 hours | ₹5,000 total |

## 2. Declines
Transactions over a limit are declined with failure code `LIMIT_EXCEEDED` (or `COOLING_PERIOD` for the
new-device rule). No money is debited.

## 3. What the support agent should do
Decision `EXPLAIN_LIMIT`: name the limit that applied, and when the customer can try again (next day, or
after the 24-hour cooling period ends). Support cannot raise limits.
