---
policy_id: P06
title: KYC Tiers and Wallet Limits
version: "2.0"
effective_date: "2026-01-20"
categories: [kyc_limit]
facts:
  min_kyc_monthly_load_inr: 10000
  min_kyc_balance_cap_inr: 10000
  full_kyc_balance_cap_inr: 200000
---
# KYC Tiers and Wallet Limits

## 1. KYC tiers
| Tier | Wallet balance cap | Monthly load limit | P2P transfers |
|---|---|---|---|
| Minimum KYC | ₹10,000 | ₹10,000 | Not allowed |
| Full KYC | ₹2,00,000 | No separate limit | Allowed |

## 2. Declines due to KYC
A transaction or wallet load that would cross a Minimum KYC limit is declined with failure code `KYC_LIMIT`.
No money is debited for these declines.

## 3. What the support agent should do
Decision `KYC_UPGRADE_REQUIRED`: explain the limit that was hit and how to complete Full KYC in the app
(Profile → Complete KYC → Aadhaar OTP + PAN). Full KYC usually completes within 24 hours.
