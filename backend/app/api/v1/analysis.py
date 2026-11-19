import uuid

from fastapi import APIRouter, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import DB
from app.collections.service import get_collection
from app.core.errors import NotFoundError
from app.models import AnalysisMessage, AnalysisSession, Document
from app.rag import service as rag
from app.schemas.analysis import (
    AskRequest,
    AskResponse,
    CitationOut,
    MessageOut,
    SessionCreate,
    SessionDetail,
    SessionOut,
)

router = APIRouter(prefix="/analysis", tags=["analysis"])


async def _message_out(db: DB, messages: list[AnalysisMessage]) -> list[MessageOut]:
    doc_ids = {c.document_id for m in messages for c in m.citations}
    docs = {}
    if doc_ids:
        rows = await db.execute(
            select(Document.id, Document.title, Document.publication_id).where(Document.id.in_(doc_ids))
        )
        docs = {r[0]: (r[1], r[2]) for r in rows.all()}
    out = []
    for m in messages:
        mo = MessageOut.model_validate(m, from_attributes=True).model_copy(update={"citations": []})
        mo.citations = [
            CitationOut.model_validate(c).model_copy(
                update={
                    "document_title": docs.get(c.document_id, (None, None))[0],
                    "publication_id": docs.get(c.document_id, (None, None))[1],
                }
            )
            for c in m.citations
        ]
        out.append(mo)
    return out


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(db: DB, collection_id: uuid.UUID | None = None) -> list[SessionOut]:
    counts = select(AnalysisMessage.session_id, func.count().label("n")).group_by(AnalysisMessage.session_id).subquery()
    stmt = select(AnalysisSession, func.coalesce(counts.c.n, 0)).outerjoin(
        counts, counts.c.session_id == AnalysisSession.id
    )
    if collection_id:
        stmt = stmt.where(AnalysisSession.collection_id == collection_id)
    rows = (await db.execute(stmt.order_by(AnalysisSession.updated_at.desc()).limit(200))).all()
    return [SessionOut.model_validate(s).model_copy(update={"message_count": n}) for s, n in rows]


@router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
async def create_session(db: DB, body: SessionCreate) -> SessionOut:
    if body.collection_id:
        await get_collection(db, body.collection_id)
    s = AnalysisSession(title=body.title or "New analysis", collection_id=body.collection_id)
    db.add(s)
    await db.commit()
    await db.refresh(s)
    return SessionOut.model_validate(s)


@router.get("/sessions/{session_id}", response_model=SessionDetail)
async def get_session(db: DB, session_id: uuid.UUID) -> SessionDetail:
    s = await db.scalar(
        select(AnalysisSession)
        .where(AnalysisSession.id == session_id)
        .options(selectinload(AnalysisSession.messages).selectinload(AnalysisMessage.citations))
    )
    if s is None:
        raise NotFoundError("Analysis session not found")
    messages = await _message_out(db, list(s.messages))
    return SessionDetail(
        id=s.id,
        title=s.title,
        collection_id=s.collection_id,
        created_at=s.created_at,
        updated_at=s.updated_at,
        message_count=len(messages),
        messages=messages,
    )


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(db: DB, session_id: uuid.UUID) -> None:
    s = await db.get(AnalysisSession, session_id)
    if s is None:
        raise NotFoundError("Analysis session not found")
    await db.delete(s)
    await db.commit()


@router.post("/sessions/{session_id}/ask", response_model=AskResponse)
async def ask(db: DB, session_id: uuid.UUID, body: AskRequest) -> AskResponse:
    """Run the RAG pipeline for a question and persist the question/answer with citations."""
    q, a = await rag.ask(db, session_id, body.question, body.strategy, body.budget, body.params, body.mode)
    q_out, a_out = await _message_out(db, [q, a])
    return AskResponse(session_id=session_id, question=q_out, answer=a_out)
