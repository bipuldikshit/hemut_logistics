"""AI Service — Thread Summarization & RAG Q&A using Google Gemini.

Why these features:
- Thread Summarization: Dispatchers losing hours catching up on overnight threads is a real pain
  point. Summarizing #route-east from the last 24 hours directly saves time and surfaces delays,
  ETAs, and action items.
- RAG Q&A: Operators need to quickly look up shipment status, BOL details, or who said what about
  a tracking number. Grounding answers in actual chat history prevents hallucination.

Production considerations:
- Would use embedding-based retrieval (pgvector or Pinecone) instead of keyword search
- Would add response caching (Redis) to avoid redundant LLM calls
- Would implement streaming via SSE or WebSocket chunks
- Would add cost monitoring and rate limiting per user/org
"""

import logging
from datetime import datetime, timezone, timedelta

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from app.db.models import Message, User, Shipment, Channel
from app.core.config import settings

logger = logging.getLogger(__name__)

# Flag for mock mode (used in tests)
MOCK_MODE = False


def set_mock_mode(enabled: bool):
    """Enable/disable mock mode for testing."""
    global MOCK_MODE
    MOCK_MODE = enabled


async def _get_channel_messages(
    db: AsyncSession,
    channel_id: str,
    hours: int = 24,
    limit: int = 200,
) -> list[dict]:
    """Fetch recent messages from a channel for AI context."""
    since = datetime.now(timezone.utc) - timedelta(hours=hours)

    result = await db.execute(
        select(Message)
        .where(
            and_(
                Message.channel_id == channel_id,
                Message.created_at >= since,
                Message.message_type != "system",
            )
        )
        .order_by(Message.created_at.asc())
        .limit(limit)
    )
    messages = result.scalars().all()

    enriched = []
    for msg in messages:
        sender_result = await db.execute(select(User).where(User.id == msg.sender_id))
        sender = sender_result.scalar_one_or_none()
        enriched.append({
            "id": msg.id,
            "sender": sender.display_name if sender else "Unknown",
            "content": msg.content,
            "timestamp": msg.created_at.strftime("%Y-%m-%d %H:%M UTC") if msg.created_at else "",
            "type": msg.message_type,
        })

    return enriched


async def _get_shipment_context(db: AsyncSession) -> str:
    """Get shipment data for RAG context."""
    result = await db.execute(select(Shipment).limit(20))
    shipments = result.scalars().all()

    if not shipments:
        return "No shipment data available."

    lines = []
    for s in shipments:
        eta_str = s.eta.strftime("%Y-%m-%d %H:%M UTC") if s.eta else "TBD"
        lines.append(
            f"Shipment {s.tracking_id}: {s.origin} → {s.destination}, "
            f"Status: {s.status}, ETA: {eta_str}, Carrier: {s.carrier}"
        )
    return "\n".join(lines)


def _format_messages_for_prompt(messages: list[dict]) -> str:
    """Format messages into a readable transcript for the LLM."""
    if not messages:
        return "No messages found in this time period."

    lines = []
    for msg in messages:
        lines.append(f"[{msg['timestamp']}] {msg['sender']}: {msg['content']}")
    return "\n".join(lines)


def _get_gemini_client():
    """Get configured Gemini client, or None if not available."""
    api_key = settings.GEMINI_API_KEY or settings.OPENAI_API_KEY  # fallback alias
    if not api_key or api_key in ("", "your-gemini-api-key", "sk-your-openai-api-key"):
        return None
    try:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        return genai.GenerativeModel(settings.GEMINI_MODEL)
    except Exception as e:
        logger.warning(f"Failed to initialize Gemini client: {e}")
        return None


async def _call_gemini(prompt: str) -> str | None:
    """Call Gemini API with the given prompt. Returns text or None on failure."""
    try:
        import asyncio
        model = _get_gemini_client()
        if model is None:
            return None

        # google-generativeai is sync, run in thread pool
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: model.generate_content(prompt)
        )
        return response.text
    except Exception as e:
        logger.error(f"Gemini API call failed: {e}")
        return None


async def summarize_channel(
    db: AsyncSession,
    channel_id: str,
    hours: int = 24,
) -> dict:
    """Summarize recent channel activity using Gemini AI.

    Returns a summary highlighting shipment updates, delays, ETAs, and action items.
    """
    # Get channel name
    channel_result = await db.execute(select(Channel).where(Channel.id == channel_id))
    channel = channel_result.scalar_one_or_none()
    channel_name = channel.name if channel else "unknown"

    # Get messages
    messages = await _get_channel_messages(db, channel_id, hours=hours)

    if not messages:
        return {
            "summary": f"No messages in #{channel_name} in the last {hours} hours.",
            "message_count": 0,
            "sources": [],
        }

    transcript = _format_messages_for_prompt(messages)
    sources = [
        {"sender": m["sender"], "timestamp": m["timestamp"], "preview": m["content"][:80]}
        for m in messages[:5]
    ]

    if MOCK_MODE:
        # Deterministic mock response for testing
        senders = list(set(m["sender"] for m in messages))
        return {
            "summary": (
                f"**Summary of #{channel_name} (last {hours}h)**\n\n"
                f"📦 **Shipment Updates:**\n"
                f"- 3 shipments discussed with tracking updates\n\n"
                f"⚠️ **Delays & Issues:**\n"
                f"- 1 delayed shipment flagged for attention\n\n"
                f"✅ **Action Items:**\n"
                f"- Follow up on pending deliveries\n"
                f"- Coordinate with warehouse team\n\n"
                f"*Based on {len(messages)} messages from {', '.join(senders[:3])}*"
            ),
            "message_count": len(messages),
            "sources": sources,
        }

    prompt = f"""You are a logistics operations assistant. Summarize the following team conversation from the #{channel_name} channel (last {hours} hours).

Focus on:
1. 📦 Shipment Updates — tracking numbers (HMT-xxxx), status changes
2. ⚠️ Delays & Issues — any delays, problems, escalations
3. 📍 ETAs & Deliveries — arrival times, completed deliveries  
4. ✅ Action Items — tasks assigned, decisions made, follow-ups needed
5. 👥 Key Participants — who contributed most

Be concise. Use bullet points. Include tracking numbers when mentioned.

Conversation:
{transcript}"""

    ai_text = await _call_gemini(prompt)

    if ai_text:
        return {
            "summary": ai_text,
            "message_count": len(messages),
            "sources": sources,
        }

    # Fallback: statistics-based summary (no AI key configured)
    senders = set(m["sender"] for m in messages)
    tracking_ids = [
        word for msg in messages for word in msg["content"].split()
        if word.startswith("HMT-")
    ]
    unique_tracking = list(dict.fromkeys(tracking_ids))

    summary_parts = [
        f"**#{channel_name} Activity (last {hours}h)**\n",
        f"📊 **{len(messages)} messages** from {len(senders)} participants: "
        f"{', '.join(list(senders)[:5])}",
    ]
    if unique_tracking:
        summary_parts.append(f"\n📦 **Shipments mentioned:** {', '.join(unique_tracking[:6])}")

    summary_parts.append(
        "\n\n💡 *For AI-powered summaries, add your Gemini API key to the GEMINI_API_KEY environment variable.*"
    )

    return {
        "summary": "\n".join(summary_parts),
        "message_count": len(messages),
        "sources": sources,
        "info": "Configure GEMINI_API_KEY for full AI summaries",
    }


async def ask_question(
    db: AsyncSession,
    question: str,
    channel_id: str | None = None,
) -> dict:
    """RAG-based Q&A over chat history and shipment data using Gemini.

    Retrieves relevant messages using keyword matching, includes shipment context,
    and answers with source citations.
    """
    # Extract keywords from question for retrieval
    stop_words = {
        "what", "where", "when", "how", "who", "is", "the", "a", "an", "of",
        "in", "for", "to", "and", "or", "on", "at", "with", "about", "are",
        "was", "were", "has", "have", "had", "do", "does", "did", "can", "could",
        "will", "would", "should", "may", "might",
    }
    keywords = [w.strip("?.!,") for w in question.lower().split() if w not in stop_words and len(w) > 2]

    # Search messages
    from sqlalchemy import or_
    query = select(Message).where(Message.message_type != "system")
    if channel_id:
        query = query.where(Message.channel_id == channel_id)

    if keywords:
        conditions = [Message.content.ilike(f"%{kw}%") for kw in keywords[:5]]
        query = query.where(or_(*conditions))

    query = query.order_by(Message.created_at.desc()).limit(30)
    result = await db.execute(query)
    messages = result.scalars().all()

    # Enrich messages with sender and channel info
    context_messages = []
    for msg in messages:
        sender_result = await db.execute(select(User).where(User.id == msg.sender_id))
        sender = sender_result.scalar_one_or_none()
        ch_result = await db.execute(select(Channel).where(Channel.id == msg.channel_id))
        ch = ch_result.scalar_one_or_none()
        context_messages.append({
            "id": msg.id,
            "sender": sender.display_name if sender else "Unknown",
            "channel": ch.name if ch else "unknown",
            "content": msg.content,
            "timestamp": msg.created_at.strftime("%Y-%m-%d %H:%M UTC") if msg.created_at else "",
        })

    sources = [
        {
            "sender": m["sender"],
            "channel": m["channel"],
            "timestamp": m["timestamp"],
            "preview": m["content"][:80],
        }
        for m in context_messages[:5]
    ]

    shipment_context = await _get_shipment_context(db)

    if MOCK_MODE:
        return {
            "answer": (
                f"Based on recent conversations and shipment data:\n\n"
                f"The information related to \"{question}\" can be found in "
                f"recent messages. {len(context_messages)} relevant messages were reviewed.\n\n"
                f"*Sources: {len(context_messages)} messages*"
            ),
            "sources": sources,
        }

    messages_context = _format_messages_for_prompt([
        {"sender": m["sender"], "content": f"[#{m['channel']}] {m['content']}", "timestamp": m["timestamp"]}
        for m in context_messages
    ])

    prompt = f"""You are a logistics operations assistant. Answer the user's question using ONLY the provided context. If the answer is not in the context, say so clearly.

Shipment Database:
{shipment_context}

Recent Messages:
{messages_context}

User Question: {question}

Rules:
1. Only use information from the provided context
2. Cite specific tracking numbers or senders when relevant
3. If unsure, say "Based on available data, I cannot confirm this"
4. Include tracking numbers, ETAs, and status when relevant
5. Be concise and direct"""

    ai_text = await _call_gemini(prompt)

    if ai_text:
        return {"answer": ai_text, "sources": sources}

    # Fallback without AI
    if context_messages:
        fallback = (
            f"I found {len(context_messages)} relevant messages for \"{question}\".\n\n"
            + "\n".join(f"• **{m['sender']}**: {m['content'][:120]}" for m in context_messages[:5])
            + "\n\n💡 *Configure GEMINI_API_KEY for full AI answers.*"
        )
    else:
        fallback = f"No messages found related to \"{question}\". Try a different search term."

    return {
        "answer": fallback,
        "sources": sources,
        "info": "Configure GEMINI_API_KEY for full AI responses",
    }


async def extract_entities(
    db: AsyncSession,
    channel_id: str,
    hours: int = 24,
) -> dict:
    """Extract logistics entities from recent messages.

    Finds and structures:
    - Tracking IDs (HMT-xxxx-xxx pattern)
    - PO / BOL numbers
    - ETAs and time references
    - Locations (origins/destinations from shipment data)
    - Action items (flagged messages)
    - Escalations (delayed/urgent keywords)

    This is intentionally fast: regex extraction runs without an LLM call.
    An optional Gemini pass enriches ambiguous items if an API key is present.
    """
    import re

    messages = await _get_channel_messages(db, channel_id, hours=hours)

    if not messages:
        return {
            "entities": {},
            "message_count": 0,
            "summary": f"No messages in the last {hours} hours to extract from.",
        }

    full_text = "\n".join(f"{m['sender']}: {m['content']}" for m in messages)

    # ── Regex extractors ──────────────────────────────────────────────────
    # Tracking IDs: HMT-2024-001 style
    tracking_ids = list(dict.fromkeys(
        re.findall(r'\bHMT-\d{4}-\d{3,}\b', full_text, re.IGNORECASE)
    ))

    # PO / BOL / REF numbers
    po_numbers = list(dict.fromkeys(
        re.findall(r'\b(?:PO|BOL|REF|ORDER)[#\-\s]?\d{4,}\b', full_text, re.IGNORECASE)
    ))

    # ETAs — various patterns (3 PM, 6 PM tomorrow, 14:30, Dec 5)
    eta_patterns = [
        r'\b\d{1,2}(?::\d{2})?\s*(?:AM|PM)\b',
        r'\b(?:ETA|eta|by|before|arrive[sd]?)\s+[\w\s,]+\d{1,2}(?::\d{2})?\s*(?:AM|PM)?\b',
        r'\b(?:tomorrow|today|tonight|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b',
        r'\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2}\b',
    ]
    all_etas = []
    for pattern in eta_patterns:
        all_etas.extend(re.findall(pattern, full_text))
    # Deduplicate, keep unique
    etas = list(dict.fromkeys(e.strip() for e in all_etas if len(e.strip()) > 2))[:8]

    # Escalations — messages containing delay/urgent/critical keywords
    escalation_keywords = re.compile(
        r'\b(delayed?|urgent|critical|stuck|customs hold|breakdown|accident|emergency|overdue|late|block(?:ed)?)\b',
        re.IGNORECASE
    )
    escalations = []
    for msg in messages:
        if escalation_keywords.search(msg["content"]):
            escalations.append({
                "sender": msg["sender"],
                "timestamp": msg["timestamp"],
                "text": msg["content"][:140],
            })

    # Action items — sentences with action verbs directed at someone
    action_keywords = re.compile(
        r'\b(please|can you|need to|must|should|follow.?up|confirm|update|check|notify|contact|call|escalate|arrange)\b',
        re.IGNORECASE
    )
    action_items = []
    for msg in messages:
        if action_keywords.search(msg["content"]):
            action_items.append({
                "sender": msg["sender"],
                "timestamp": msg["timestamp"],
                "text": msg["content"][:140],
            })

    entities = {
        "tracking_ids": tracking_ids,
        "po_numbers": po_numbers,
        "etas": etas,
        "escalations": escalations[:5],
        "action_items": action_items[:5],
    }

    # Optional: Gemini enrichment for a richer extraction
    enriched_summary = None
    if not MOCK_MODE:
        entity_prompt = f"""You are a logistics operations assistant. From the conversation below, extract and structure key logistics entities.

Return ONLY a short structured summary (no JSON), covering:
- Tracking IDs mentioned and their status
- Key ETAs and deadlines
- Escalations or delays needing attention
- Action items assigned to specific people

Conversation:
{full_text[:3000]}"""

        enriched_summary = await _call_gemini(entity_prompt)

    return {
        "entities": entities,
        "message_count": len(messages),
        "ai_summary": enriched_summary,
        "hours": hours,
    }

