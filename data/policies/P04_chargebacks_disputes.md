---
policy_id: P04
title: Chargebacks and Disputes
version: "4.0"
effective_date: "2026-05-10"
categories: [dispute]
facts:
  dispute_window_days: {CARD: 120, UPI: 30, NETBANKING: 30, WALLET: 30}
  dispute_team_threshold_inr: 10000
---
# Chargebacks and Disputes

## 1. Scope
A dispute is raised when a **successful** payment was made to a merchant but the goods or services were not
delivered, were materially different from what was described, or the merchant refused a promised refund.
Unauthorised transactions are **not** disputes; they follow the fraud policy P05.

## 2. Dispute windows
| Payment rail | Window to raise a dispute (from transaction date) |
|---|---|
| Card | 120 days |
| UPI | 30 days |
| Net banking | 30 days |
| Wallet | 30 days |

## 3. What the support agent should do
- **Within the window:** decision `RAISE_DISPUTE`. Log the dispute with the reason and tell the customer the merchant has 30 days to respond.
- **Outside the window:** decision `DISPUTE_TIME_BARRED`. Explain politely that the network rules do not allow a dispute after the window.
- Disputes for amounts **above ₹10,000** must be handed to the Disputes team (escalate) even if they are within the window.

## 4. Evidence
Ask the customer for the order ID, delivery promise date, and any merchant communication.
