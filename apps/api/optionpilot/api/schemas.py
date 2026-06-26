"""API request/response schemas (Pydantic v2). Input validation per spec §20/§21."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    mode: str


class UserIdeaRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=16)
    user_thesis: str | None = Field(default=None, max_length=4000)
    requested_direction: str = Field(default="AI_DECIDES")
    allowed_strategy_types: list[str] = Field(default_factory=lambda: ["LONG_CALL", "LONG_PUT"])
    maximum_risk: Decimal | None = None


class AnalysisRunRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=16)
    requested_direction: str = "AI_DECIDES"
    user_thesis: str | None = None


class PaperTradeRequest(BaseModel):
    quantity: int | None = Field(default=None, ge=1, le=100)


class CloseTradeRequest(BaseModel):
    quantity: int = Field(ge=1, le=1000)
    reason: str = "USER_MANUAL"


class KillSwitchRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
    full_shutdown: bool = False


class PromotionRequest(BaseModel):
    target_mode: str
    acknowledge_risks: bool = False


class RejectRequest(BaseModel):
    reason: str = Field(default="user_rejected", max_length=500)
