"""AI API endpoints — Thread Summarization, RAG Q&A, and Entity Extraction."""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.db.models import Channel, Membership
from app.core.security import get_current_user
from app.services.ai_service import summarize_channel, ask_question, extract_entities
from sqlalchemy import select, and_

router = APIRouter(prefix="/api/ai", tags=["ai"])


class SummarizeRequest(BaseModel):
    hours: int = 24


class AskRequest(BaseModel):
    question: str
    channel_id: str | None = None


class ExtractRequest(BaseModel):
    hours: int = 24


async def _check_membership(channel_id: str, user_id: str, db: AsyncSession):
    """Verify channel exists and user is a member. Raises 404/403 on failure."""
    channel = await db.execute(select(Channel).where(Channel.id == channel_id))
    if not channel.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Channel not found")

    membership = await db.execute(
        select(Membership).where(
            and_(
                Membership.user_id == user_id,
                Membership.channel_id == channel_id,
            )
        )
    )
    if not membership.scalar_one_or_none():
        raise HTTPException(status_code=403, detail="Not a member of this channel")


@router.post("/summarize/{channel_id}")
async def summarize(
    channel_id: str,
    data: SummarizeRequest = SummarizeRequest(),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Summarize recent activity in a channel.

    Returns an AI-generated summary highlighting shipment updates, delays, ETAs,
    and action items. Falls back to a statistics-based summary if no AI key is configured.
    """
    await _check_membership(channel_id, current_user["id"], db)
    result = await summarize_channel(db, channel_id, hours=data.hours)
    return result


@router.post("/ask")
async def ask(
    data: AskRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Ask a question about chat history and shipment data (RAG Q&A).

    Uses keyword retrieval to ground the answer in actual messages and
    shipment records. Returns an answer with source citations.
    """
    if not data.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    result = await ask_question(db, data.question, channel_id=data.channel_id)
    return result


@router.post("/extract/{channel_id}")
async def extract(
    channel_id: str,
    data: ExtractRequest = ExtractRequest(),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Extract logistics entities from recent channel messages.

    Identifies and structures:
    - Tracking IDs (HMT-xxxx-xxx)
    - PO / BOL numbers
    - ETAs and time references
    - Escalations (delayed/urgent/critical messages)
    - Action items (messages requiring follow-up)

    Uses fast regex extraction (no LLM cost), with optional Gemini enrichment.
    """
    await _check_membership(channel_id, current_user["id"], db)
    result = await extract_entities(db, channel_id, hours=data.hours)
    return result
