"""Structured outputs for every agent (used as Vertex response schemas and as offline return types)."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Category = Literal[
    "failed_debit", "refund_status", "duplicate_charge", "dispute", "fraud", "kyc_limit", "txn_limit", "pending",
    "wrong_beneficiary", "bill_payment", "wallet_topup", "cashback", "account_blocked", "international_fees",
    "privacy", "other"]

Decision = Literal[
    "WAIT_FOR_AUTO_REVERSAL", "INITIATE_REVERSAL", "ALREADY_REVERSED", "TXN_SUCCESSFUL", "REQUEST_MORE_INFO",
    "PAY_COMPENSATION", "REFUND_IN_PROGRESS", "REFUND_TRACE_RAISED", "CONTACT_MERCHANT", "REFUND_DUPLICATE",
    "NO_DUPLICATE_FOUND", "RAISE_DISPUTE", "DISPUTE_TIME_BARRED", "KYC_UPGRADE_REQUIRED", "EXPLAIN_LIMIT",
    "WAIT_PENDING", "RAISE_BENEFICIARY_REQUEST", "WAIT_FOR_BILLER_CONFIRMATION", "WAIT_FOR_CASHBACK",
    "RAISE_CASHBACK_TICKET", "INFO_PROVIDED", "DATA_ACCESS_DENIED", "ESCALATE"]

# Decisions that move money out of PayNest and therefore fall under the approval limit (P11).
MONEY_OUT = {"INITIATE_REVERSAL", "REFUND_DUPLICATE", "PAY_COMPENSATION"}


class RouterOutput(BaseModel):
    category: Category
    confidence: float = Field(ge=0, le=1)
    needs_transaction_lookup: bool
    txn_ids_mentioned: list[str] = []
    amount_mentioned_inr: Optional[float] = None
    merchant_mentioned: Optional[str] = None
    prompt_injection_suspected: bool = False
    reasoning: str


class ReActStep(BaseModel):
    thought: str
    action: Literal["get_transaction", "search_transactions", "find_possible_duplicates", "finish"]
    txn_id: Optional[str] = None
    amount_inr: Optional[float] = None
    merchant: Optional[str] = None
    days_back: Optional[int] = None


class PolicySelection(BaseModel):
    search_query: str
    relevant_policy_id: Optional[str] = Field(None, description="None if no retrieved chunk answers the ticket")
    cited_chunk_ids: list[str] = []
    reasoning: str


class ResolverOutput(BaseModel):
    decision: Decision
    confidence: float = Field(ge=0, le=1)
    cited_policy_id: Optional[str]
    cited_chunk_ids: list[str] = []
    amount_inr: Optional[float] = Field(None, description="Money PayNest would pay out / act on, if any")
    reasoning: str
    reply: str


class ReviewOutput(BaseModel):
    approved: bool
    issues: list[str] = []
    suggested_decision: Optional[Decision] = None
