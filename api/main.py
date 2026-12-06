"""HTTP API for grounded search, temporal views, comparison and monitoring."""
from __future__ import annotations

from datetime import date
import hashlib
import hmac
import json
import logging
import os
from typing import Literal, Optional
from uuid import UUID

import httpx
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from api.db import connection, dict_cursor, one, rows
from api.services import compare_text, temporal_status

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("mizan.api")
app = FastAPI(title="El-Mizan Legal Intelligence API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type", "X-Admin-Token"],
)


class AssistantRequest(BaseModel):
    query: str = Field(min_length=3, max_length=2000)
    as_of: Optional[date] = None


class SubscriptionRequest(BaseModel):
    subscriber_id: UUID
    law_id: Optional[UUID] = None
    topic: Optional[str] = Field(default=None, max_length=120)


class VerificationRequest(BaseModel):
    effective_from: date
    effective_to: Optional[date] = None
    published_on: Optional[date] = None
    source_tier: str = Field(min_length=2, max_length=100)


class ProcedureRequest(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    topic: str = Field(min_length=2, max_length=120)
    jurisdiction: Optional[str] = None
    steps: list[str] = Field(min_length=1)
    required_documents: list[str] = Field(default_factory=list)
    responsible_authority: Optional[str] = None
    source_url: str = Field(min_length=8, max_length=2000)
    source_tier: str = Field(min_length=2, max_length=100)
    currentness_note: Optional[str] = None


class ProcedureVerifyRequest(BaseModel):
    verified_on: date


class AmendmentVerifyRequest(BaseModel):
    source_tier: Literal["official_gazette", "government", "official_agency"]
    published_on: Optional[date] = None
    effective_date: Optional[date] = None


def require_admin(token: Optional[str]) -> None:
    expected = os.getenv("ADMIN_TOKEN")
    if not expected:
        raise HTTPException(503, "Administrative actions are disabled: set ADMIN_TOKEN.")
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(403, "Invalid administrative token.")


def row_json(row: dict) -> dict:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else str(v) if isinstance(v, UUID) else v)
            for k, v in row.items()}


def lexical_search(cur, query: str, limit: int, verified_only: bool = False, as_of: Optional[date] = None):
    clauses = ["(to_tsvector('simple',v.content) @@ plainto_tsquery('simple',%s) OR "
               "v.content ILIKE %s OR l.title ILIKE %s OR v.article_number ILIKE %s)"]
    params: list = [query, f"%{query}%", f"%{query}%", f"%{query}%"]
    if verified_only:
        clauses.append("v.is_verified = TRUE")
        clauses.append("v.effective_from IS NOT NULL")
        clauses.append("v.effective_from <= CURRENT_DATE")
        clauses.append("(v.effective_to IS NULL OR v.effective_to >= CURRENT_DATE)")
    if as_of:
        clauses.extend(["v.is_verified = TRUE", "v.effective_from IS NOT NULL",
                        "v.effective_from <= %s", "(v.effective_to IS NULL OR v.effective_to >= %s)"])
        params.extend([as_of, as_of])
    params.append(limit)
    cur.execute(f"""
        SELECT v.version_id, v.law_id, l.law_number, l.year, l.title,
               v.article_number, v.content, v.source_url, v.source_tier,
               v.is_verified, v.published_on, v.effective_from, v.effective_to,
               v.text_status,v.currentness_note,v.record_id,v.source_name,v.corroborating_source_url,
               v.retrieved_on,v.retrieved_at,
               similarity(v.content, %s) AS relevance
        FROM law_versions v JOIN laws l USING(law_id)
        WHERE {' AND '.join(clauses)}
        ORDER BY v.is_verified DESC, relevance DESC, v.retrieved_at DESC
        LIMIT %s
    """, [query, *params])
    return rows(cur)


async def embed_text(text: str) -> Optional[list[float]]:
    key = os.getenv("OPENAI_API_KEY")
    model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
    if not key:
        return None
    base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(f"{base}/embeddings", headers={"Authorization": f"Bearer {key}"},
                                     json={"model": model, "input": text})
        response.raise_for_status()
    return response.json()["data"][0]["embedding"]


async def semantic_search(query: str, limit: int, as_of: Optional[date] = None):
    embedding = await embed_text(query)
    if embedding is None:
        return None
    vector = "[" + ",".join(str(float(x)) for x in embedding) + "]"
    clauses = ["v.is_verified = TRUE", "v.effective_from IS NOT NULL"]
    date_params: list = []
    if as_of:
        clauses.extend(["v.effective_from <= %s", "(v.effective_to IS NULL OR v.effective_to >= %s)"])
        date_params.extend([as_of, as_of])
    else:
        clauses.append("v.effective_from <= CURRENT_DATE")
        clauses.append("(v.effective_to IS NULL OR v.effective_to >= CURRENT_DATE)")
    params = [vector, *date_params, vector, limit]
    with connection() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(f"""
                SELECT v.version_id,v.law_id,l.law_number,l.year,l.title,v.article_number,
                       v.content,v.source_url,v.source_tier,v.is_verified,v.published_on,
                       v.effective_from,v.effective_to,v.retrieved_on,v.retrieved_at,v.text_status,v.currentness_note,
                       v.record_id,v.source_name,v.corroborating_source_url,
                       1-(e.embedding <=> %s::vector) AS relevance
                FROM article_embeddings e JOIN law_versions v USING(version_id)
                JOIN laws l USING(law_id)
                WHERE {' AND '.join(clauses)}
                ORDER BY e.embedding <=> %s::vector LIMIT %s
            """, params)
            return rows(cur)


async def retrieve(query: str, limit: int = 8, verified_only: bool = False,
                   as_of: Optional[date] = None) -> tuple[list[dict], str]:
    semantic = None
    try:
        semantic = await semantic_search(query, limit, as_of) if verified_only or as_of else None
    except httpx.HTTPError:
        logger.exception("Embedding provider request failed")
        semantic = None
    with connection() as conn:
        with dict_cursor(conn) as cur:
            lexical = lexical_search(cur, query, limit, verified_only, as_of)
    if not semantic:
        return lexical, "keyword_fallback"
    combined = {}
    for rank, item in enumerate(semantic, start=1):
        key = str(item["version_id"])
        combined[key] = {**item, "rrf_score": 1 / (60 + rank)}
    for rank, item in enumerate(lexical, start=1):
        key = str(item["version_id"])
        if key in combined:
            combined[key]["rrf_score"] += 1 / (60 + rank)
        else:
            combined[key] = {**item, "rrf_score": 1 / (60 + rank)}
    return sorted(combined.values(), key=lambda x: x["rrf_score"], reverse=True)[:limit], "hybrid_rrf"


async def generate_grounded_answer(query: str, sources: list[dict], as_of: Optional[date]):
    key = os.getenv("OPENAI_API_KEY")
    model = os.getenv("LLM_MODEL")
    if not key or not model:
        return None
    source_text = "\n\n".join(
        f"[S{i}] {s['title']}، القانون {s['law_number']}/{s['year']}، المادة {s['article_number']}\n"
        f"النص: {s['content']}\nالمصدر: {s['source_url']}\n"
        f"حالة النص: {s['text_status']}، ملاحظة الحداثة: {s['currentness_note']}\n"
        f"فترة السريان الموثقة: {s['effective_from']} — {s['effective_to']}"
        for i, s in enumerate(sources, start=1)
    )
    system = (
        "أجب باللغة العربية اعتمادًا حصريًا على المقاطع [S#]. لا تستنتج إجراءً أو حكمًا غير موجود بالنص. "
        "اذكر أرقام المواد والقوانين واستشهد بصيغة [S#]. إذا كانت المصادر لا تكفي أو لا تثبت السريان في التاريخ المطلوب، "
        "قل بوضوح إن المعلومة غير مؤكدة وامتنع عن الجزم. هذه معلومات عامة وليست استشارة قانونية."
    )
    base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": model, "temperature": 0, "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": f"التاريخ المطلوب: {as_of or 'اليوم'}\nالسؤال: {query}\n\nالمصادر:\n{source_text}"}
            ]})
        response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]


@app.get("/api/health")
def health():
    try:
        with connection() as conn, dict_cursor(conn) as cur:
            cur.execute("SELECT 1 AS ok")
            one(cur)
        return {"status": "ok", "database": "connected"}
    except Exception as exc:
        logger.exception("Health check failed")
        raise HTTPException(503, "Database unavailable") from exc


@app.get("/api/laws")
def list_laws(q: Optional[str] = None, limit: int = Query(100, ge=1, le=500)):
    with connection() as conn, dict_cursor(conn) as cur:
        if q:
            cur.execute("""SELECT law_id,law_number,year,title,category::TEXT AS category,
                         status::TEXT AS status,issue_date,source_url FROM laws
                         WHERE title ILIKE %s OR law_number ILIKE %s
                         ORDER BY year DESC,law_number LIMIT %s""", (f"%{q}%", f"%{q}%", limit))
        else:
            cur.execute("""SELECT law_id,law_number,year,title,category::TEXT AS category,
                         status::TEXT AS status,issue_date,source_url FROM laws
                         ORDER BY year DESC,law_number LIMIT %s""", (limit,))
        return [row_json(r) for r in rows(cur)]


@app.get("/api/search")
async def search(q: str = Query(min_length=2, max_length=500),
                 as_of: Optional[date] = None, limit: int = Query(10, ge=1, le=50)):
    found, mode = await retrieve(q, limit, as_of=as_of)
    return {"query": q, "as_of": as_of, "retrieval_mode": mode,
            "currentness_warning": "لا تُعامل النسخ مجهولة تاريخ السريان كنص نافذ لتاريخ محدد.",
            "results": [row_json(r) for r in found]}


@app.post("/api/assistant")
async def assistant(body: AssistantRequest):
    sources, mode = await retrieve(body.query, 8, verified_only=True, as_of=body.as_of)
    answer = None
    status = "insufficient_verified_sources"
    if sources:
        try:
            answer = await generate_grounded_answer(body.query, sources, body.as_of)
            status = "answered" if answer else "retrieval_only_model_not_configured"
        except httpx.HTTPError:
            logger.exception("Grounded answer provider request failed")
            status = "answer_provider_unavailable"
    with connection() as conn, dict_cursor(conn) as cur:
        if body.as_of:
            cur.execute("SELECT mizan_upsert_date(%s) AS date_key", (body.as_of,))
            date_key = one(cur)["date_key"]
        else:
            date_key = None
        cur.execute("""INSERT INTO fact_legal_queries(query_hash,requested_date_key,retrieved_count,answer_status)
                       VALUES (%s,%s,%s,%s)""",
                    (hashlib.sha256(body.query.strip().encode("utf-8")).hexdigest(),
                     date_key, len(sources), status))
    return {"answer": answer, "status": status, "retrieval_mode": mode,
            "sources": [row_json(r) for r in sources],
            "disclaimer": "المحتوى معلومات عامة وليس بديلًا عن مراجعة محامٍ. لا توجد إجابة مؤكدة دون مصادر موثقة."}


@app.get("/api/laws/{law_id}/timeline")
def timeline(law_id: UUID, as_of: Optional[date] = None):
    with connection() as conn, dict_cursor(conn) as cur:
        cur.execute("""SELECT l.law_id,l.law_number,l.year,l.title,v.version_id,v.article_number,
                      v.version_label,v.content,v.source_url,v.source_tier,v.published_on,
                      v.text_status,v.currentness_note,v.record_id,v.source_name,v.corroborating_source_url,
                      v.effective_from,v.effective_to,v.retrieved_on,v.retrieved_at,v.is_verified
                      FROM laws l JOIN law_versions v USING(law_id) WHERE l.law_id=%s
                      ORDER BY v.article_number,v.retrieved_at""", (str(law_id),))
        versions = rows(cur)
    if not versions:
        raise HTTPException(404, "Law or version history not found.")
    for item in versions:
        item["temporal_status"] = temporal_status(item, as_of or date.today())
    return {"law": {"law_id": str(law_id), "law_number": versions[0]["law_number"],
                     "year": versions[0]["year"], "title": versions[0]["title"]},
            "as_of": as_of, "versions": [row_json(x) for x in versions],
            "warning": "تاريخ النشر وتاريخ بدء السريان منفصلان. التواريخ المجهولة لا تُستنتج من تاريخ الإصدار أو الجمع."}


@app.get("/api/laws/{law_id}/versions")
def list_versions(law_id: UUID, article_number: Optional[str] = None):
    with connection() as conn,dict_cursor(conn) as cur:
        params=[str(law_id)]
        sql="""SELECT version_id,article_number,version_label,source_url,source_tier,
                 published_on,effective_from,effective_to,retrieved_on,retrieved_at,is_verified
                 FROM law_versions WHERE law_id=%s"""
        if article_number is not None:
            sql += " AND article_number=%s"
            params.append(article_number)
        sql += " ORDER BY article_number,retrieved_at"
        cur.execute(sql,params)
        found=rows(cur)
    return [row_json(x) for x in found]


@app.get("/api/compare/versions")
def compare_versions(old_version_id: UUID, new_version_id: UUID):
    if old_version_id == new_version_id:
        raise HTTPException(422,"Choose two different versions.")
    with connection() as conn,dict_cursor(conn) as cur:
        cur.execute("""SELECT v.version_id,v.law_id,l.law_number,l.year,l.title,v.article_number,
                      v.version_label,v.content,v.source_url,v.published_on,v.effective_from,
                      v.text_status,v.currentness_note,v.record_id,v.source_name,v.corroborating_source_url,
                      v.effective_to,v.is_verified FROM law_versions v JOIN laws l USING(law_id)
                      WHERE v.version_id=ANY(%s::uuid[])""",
                    ([str(old_version_id),str(new_version_id)],))
        items=rows(cur)
    by_id={str(x["version_id"]):x for x in items}
    if len(by_id)!=2:
        raise HTTPException(404,"One or both versions were not found.")
    old,new=by_id[str(old_version_id)],by_id[str(new_version_id)]
    return {"old_version":row_json({k:v for k,v in old.items() if k!="content"}),
            "new_version":row_json({k:v for k,v in new.items() if k!="content"}),
            "article_changes":compare_text(old["content"],new["content"]),
            "same_law":old["law_id"]==new["law_id"],
            "warning":"هذه مقارنة آلية حرفية/سطرية. لا تثبت العلاقة التشريعية أو الأثر القانوني؛ راجع توثيق التعديل والمصدر الرسمي."}


@app.get("/api/compare")
def compare_laws(old_law_id: UUID, new_law_id: UUID):
    if old_law_id == new_law_id:
        raise HTTPException(422, "Choose two different law records.")
    with connection() as conn, dict_cursor(conn) as cur:
        laws = {}
        for law_id in (old_law_id, new_law_id):
            cur.execute("SELECT law_id,law_number,year,title,source_url FROM laws WHERE law_id=%s", (str(law_id),))
            law = one(cur)
            if not law:
                raise HTTPException(404, f"Law not found: {law_id}")
            cur.execute("SELECT article_number,content FROM articles WHERE law_id=%s ORDER BY article_number", (str(law_id),))
            law["articles"] = rows(cur)
            laws[law_id] = law
        cur.execute("""SELECT relationship,change_type,amended_article_number,amending_article_number,
                      effective_date,published_on,source_url,evidence_note FROM law_amendments
                      WHERE amended_law_id=%s AND amending_law_id=%s AND is_verified=TRUE""",
                    (str(old_law_id), str(new_law_id)))
        relationship = rows(cur)
    old_map = {x["article_number"]: x["content"] for x in laws[old_law_id]["articles"]}
    new_map = {x["article_number"]: x["content"] for x in laws[new_law_id]["articles"]}
    changes = []
    for number in sorted(set(old_map) | set(new_map)):
        if number not in old_map:
            changes.append({"article_number": number, "change": "added", "new_text": new_map[number]})
        elif number not in new_map:
            changes.append({"article_number": number, "change": "missing_in_new_record", "old_text": old_map[number]})
        elif old_map[number] != new_map[number]:
            changes.append({"article_number": number, "change": "text_changed",
                            "diff": compare_text(old_map[number], new_map[number])})
    return {"old_law": row_json({k:v for k,v in laws[old_law_id].items() if k!="articles"}),
            "new_law": row_json({k:v for k,v in laws[new_law_id].items() if k!="articles"}),
            "amendment_relationships": [row_json(x) for x in relationship],
            "article_changes": changes,
            "warning": "هذه مقارنة نصية بين السجلات المتاحة وليست تفسيرًا قانونيًا لأثر التعديل."}


@app.get("/api/graph")
def legal_graph(law_id: Optional[UUID] = None, limit: int = Query(200, ge=1, le=1000)):
    sql = """SELECT a.amendment_id,a.amended_law_id,a.amending_law_id,a.amended_article_number,
             a.amending_article_number,a.relationship,a.change_type,a.effective_date,a.source_url,
             old.law_number AS old_number,old.year AS old_year,old.title AS old_title,
             new.law_number AS new_number,new.year AS new_year,new.title AS new_title
             FROM law_amendments a JOIN laws old ON old.law_id=a.amended_law_id
             JOIN laws new ON new.law_id=a.amending_law_id WHERE a.is_verified=TRUE"""
    params: list = []
    if law_id:
        sql += " AND (a.amended_law_id=%s OR a.amending_law_id=%s)"
        params.extend([str(law_id), str(law_id)])
    sql += " ORDER BY a.recorded_at DESC LIMIT %s"
    params.append(limit)
    with connection() as conn, dict_cursor(conn) as cur:
        cur.execute(sql, params)
        edges = rows(cur)
    nodes = {}
    for edge in edges:
        nodes[str(edge["amended_law_id"])] = {"id": str(edge["amended_law_id"]),"number": edge["old_number"],"year": edge["old_year"],"title": edge["old_title"]}
        nodes[str(edge["amending_law_id"])] = {"id": str(edge["amending_law_id"]),"number": edge["new_number"],"year": edge["new_year"],"title": edge["new_title"]}
    return {"nodes": list(nodes.values()), "edges": [row_json(e) for e in edges],
            "warning": "الخريطة تعرض العلاقات المسجلة فقط؛ غياب رابط لا يعني عدم وجود علاقة تشريعية."}


@app.get("/api/procedures")
def procedures(q: Optional[str] = None, limit: int = Query(50, ge=1, le=200)):
    with connection() as conn, dict_cursor(conn) as cur:
        if q:
            cur.execute("""SELECT procedure_id,title,topic,jurisdiction,steps,required_documents,
                          responsible_authority,source_url,source_tier,verified_on,currentness_note
                          FROM legal_procedures WHERE is_verified=TRUE AND
                          (title ILIKE %s OR topic ILIKE %s) ORDER BY verified_on DESC LIMIT %s""",
                        (f"%{q}%",f"%{q}%",limit))
        else:
            cur.execute("""SELECT procedure_id,title,topic,jurisdiction,steps,required_documents,
                          responsible_authority,source_url,source_tier,verified_on,currentness_note
                          FROM legal_procedures WHERE is_verified=TRUE
                          ORDER BY verified_on DESC LIMIT %s""",(limit,))
        result=rows(cur)
    return {"procedures":[row_json(x) for x in result],
            "message":None if result else "لا توجد إجراءات موثقة مطابقة بعد. لم يتم توليد خطوات أو مستندات من تلقاء النظام."}


@app.post("/api/subscriptions")
def subscribe(body: SubscriptionRequest):
    if not body.law_id and not body.topic:
        raise HTTPException(422, "Provide law_id or topic.")
    with connection() as conn, dict_cursor(conn) as cur:
        if body.law_id:
            cur.execute("SELECT 1 FROM laws WHERE law_id=%s", (str(body.law_id),))
            if not cur.fetchone():
                raise HTTPException(404, "Law not found.")
        cur.execute("""SELECT subscription_id FROM legal_subscriptions
                      WHERE subscriber_id=%s AND law_id IS NOT DISTINCT FROM %s
                      AND topic IS NOT DISTINCT FROM %s""",
                    (str(body.subscriber_id),str(body.law_id) if body.law_id else None,body.topic))
        found=one(cur)
        if found:
            return {"subscription_id":str(found["subscription_id"]),"created":False}
        cur.execute("""INSERT INTO legal_subscriptions(subscriber_id,law_id,topic)
                      VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING subscription_id""",
                    (str(body.subscriber_id),str(body.law_id) if body.law_id else None,body.topic))
        inserted=one(cur)
        if inserted:
            return {"subscription_id":str(inserted["subscription_id"]),"created":True}
        cur.execute("""SELECT subscription_id FROM legal_subscriptions
                      WHERE subscriber_id=%s AND law_id IS NOT DISTINCT FROM %s
                      AND topic IS NOT DISTINCT FROM %s""",
                    (str(body.subscriber_id),str(body.law_id) if body.law_id else None,body.topic))
        existing=one(cur)
        return {"subscription_id":str(existing["subscription_id"]),"created":False}


@app.get("/api/subscriptions/{subscriber_id}/notifications")
def notifications(subscriber_id: UUID, unread_only: bool = True):
    with connection() as conn, dict_cursor(conn) as cur:
        cur.execute("""INSERT INTO legal_notifications(subscription_id,version_id)
                      SELECT s.subscription_id,v.version_id FROM legal_subscriptions s
                      JOIN law_versions v ON (s.law_id=v.law_id OR
                          (s.topic IS NOT NULL AND EXISTS(SELECT 1 FROM laws l WHERE l.law_id=v.law_id
                          AND (l.category::TEXT ILIKE s.topic OR l.title ILIKE '%'||s.topic||'%'))))
                      WHERE s.subscriber_id=%s AND v.created_at>s.created_at
                      AND v.is_verified=TRUE
                      ON CONFLICT(subscription_id,version_id) DO NOTHING""", (str(subscriber_id),))
        sql="""SELECT n.notification_id,n.created_at,n.read_at,l.law_id,l.law_number,l.year,l.title,
                 v.version_id,v.article_number,v.source_url,v.published_on,v.effective_from,v.effective_to
                 FROM legal_notifications n JOIN legal_subscriptions s USING(subscription_id)
                 JOIN law_versions v USING(version_id) JOIN laws l USING(law_id)
                 WHERE s.subscriber_id=%s"""
        if unread_only:
            sql += " AND n.read_at IS NULL"
        sql += " ORDER BY n.created_at DESC LIMIT 200"
        cur.execute(sql,(str(subscriber_id),))
        return [row_json(x) for x in rows(cur)]


@app.patch("/api/notifications/{notification_id}/read")
def mark_notification_read(notification_id: UUID, subscriber_id: UUID):
    with connection() as conn, dict_cursor(conn) as cur:
        cur.execute("""UPDATE legal_notifications n SET read_at=now()
                      FROM legal_subscriptions s WHERE n.subscription_id=s.subscription_id
                      AND n.notification_id=%s AND s.subscriber_id=%s RETURNING n.notification_id""",
                    (str(notification_id),str(subscriber_id)))
        if not cur.fetchone():
            raise HTTPException(404,"Notification not found.")
    return {"status":"read"}


@app.get("/api/analytics")
def analytics():
    with connection() as conn, dict_cursor(conn) as cur:
        cur.execute("""SELECT (SELECT count(*) FROM laws) AS laws,
            (SELECT count(*) FROM articles) AS articles,
            (SELECT count(*) FROM law_versions) AS versions,
            (SELECT count(*) FROM law_versions WHERE is_verified) AS verified_versions,
            (SELECT count(*) FROM legal_procedures WHERE is_verified) AS verified_procedures,
            (SELECT count(*) FROM laws WHERE source_url IS NULL OR source_url='') AS laws_missing_source,
            (SELECT count(*) FROM (SELECT law_number,year FROM laws GROUP BY law_number,year HAVING count(*)>1) d) AS duplicate_law_keys,
            (SELECT count(*) FROM data_quality_results WHERE check_name='incomplete_article' AND NOT passed) AS incomplete_articles,
            (SELECT count(*) FROM data_quality_results WHERE NOT passed) AS failed_quality_checks,
            (SELECT count(*) FROM scrape_log WHERE status='failed') AS failed_pipeline_runs,
            (SELECT max(created_at) FROM scrape_log) AS last_pipeline_run,
            (SELECT max(COALESCE(retrieved_on,retrieved_at::DATE)) FROM law_versions) AS last_source_update""")
        metrics=one(cur)
        cur.execute("""SELECT status,count(*) AS runs FROM scrape_log GROUP BY status ORDER BY status""")
        run_statuses=rows(cur)
        cur.execute("""SELECT source_url,count(*) AS versions,max(retrieved_at) AS last_seen
                      FROM law_versions GROUP BY source_url ORDER BY last_seen DESC LIMIT 20""")
        sources=rows(cur)
    return {"metrics":row_json(metrics),"pipeline_runs_by_status":run_statuses,
            "source_freshness":[row_json(x) for x in sources]}


@app.post("/api/admin/versions/{version_id}/verify")
def verify_version(version_id: UUID, body: VerificationRequest,
                   x_admin_token: Optional[str] = Header(default=None)):
    require_admin(x_admin_token)
    if body.source_tier not in {"official_gazette", "government", "official_agency"}:
        raise HTTPException(422,"Verification requires an official Gazette or government source tier.")
    if body.effective_to and body.effective_to < body.effective_from:
        raise HTTPException(422,"effective_to must not precede effective_from.")
    with connection() as conn, dict_cursor(conn) as cur:
        cur.execute("""SELECT law_id,article_number FROM law_versions WHERE version_id=%s FOR UPDATE""",(str(version_id),))
        current=one(cur)
        if not current:
            raise HTTPException(404,"Version not found.")
        cur.execute("""SELECT 1 FROM law_versions WHERE law_id=%s
                      AND article_number IS NOT DISTINCT FROM %s AND is_verified=TRUE
                      AND version_id<>%s AND effective_from<=COALESCE(%s,'infinity'::date)
                      AND COALESCE(effective_to,'infinity'::date)>=%s LIMIT 1""",
                    (current["law_id"],current["article_number"],str(version_id),body.effective_to,body.effective_from))
        if cur.fetchone():
            raise HTTPException(409,"Verified effective periods overlap for this article.")
        cur.execute("""UPDATE law_versions SET effective_from=%s,effective_to=%s,published_on=%s,
                      source_tier=%s,is_verified=TRUE WHERE version_id=%s RETURNING version_id""",
                    (body.effective_from,body.effective_to,body.published_on,body.source_tier,str(version_id)))
        cur.execute("""UPDATE laws SET last_verified_at=now(),source_tier=%s,
                      published_on=COALESCE(%s,published_on),text_status='verified' WHERE law_id=%s""",
                    (body.source_tier,body.published_on,current["law_id"]))
    return {"version_id":str(version_id),"is_verified":True}


@app.post("/api/admin/procedures")
def add_procedure(body: ProcedureRequest,x_admin_token:Optional[str]=Header(default=None)):
    require_admin(x_admin_token)
    if not body.source_url.startswith(("https://","http://")):
        raise HTTPException(422,"source_url must be http(s).")
    with connection() as conn, dict_cursor(conn) as cur:
        cur.execute("""INSERT INTO legal_procedures(title,topic,jurisdiction,steps,required_documents,
                      responsible_authority,source_url,source_tier,currentness_note,is_verified)
                      VALUES (%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s,%s,%s,FALSE)
                      RETURNING procedure_id""",
                    (body.title,body.topic,body.jurisdiction,json.dumps(body.steps,ensure_ascii=False),
                     json.dumps(body.required_documents,ensure_ascii=False),body.responsible_authority,
                     body.source_url,body.source_tier,body.currentness_note))
        procedure_id=one(cur)["procedure_id"]
    return {"procedure_id":str(procedure_id),"is_verified":False,
            "message":"أُضيفت للمراجعة ولم تظهر في دليل المستخدمين قبل التحقق."}


@app.post("/api/admin/procedures/{procedure_id}/verify")
def verify_procedure(procedure_id:UUID,body:ProcedureVerifyRequest,
                     x_admin_token:Optional[str]=Header(default=None)):
    require_admin(x_admin_token)
    with connection() as conn,dict_cursor(conn) as cur:
        cur.execute("""UPDATE legal_procedures SET is_verified=TRUE,verified_on=%s
                      WHERE procedure_id=%s AND source_tier IN ('official_gazette','government','official_agency')
                      RETURNING procedure_id""",(body.verified_on,str(procedure_id)))
        if not cur.fetchone():
            raise HTTPException(404,"Procedure not found.")
    return {"procedure_id":str(procedure_id),"is_verified":True}


@app.post("/api/admin/amendments/{amendment_id}/verify")
def verify_amendment(amendment_id:UUID,body:AmendmentVerifyRequest,
                     x_admin_token:Optional[str]=Header(default=None)):
    require_admin(x_admin_token)
    with connection() as conn,dict_cursor(conn) as cur:
        cur.execute("""UPDATE law_amendments SET is_verified=TRUE,source_tier=%s,
                      published_on=%s,effective_date=COALESCE(%s,effective_date),text_status='verified'
                      WHERE amendment_id=%s RETURNING amendment_id""",
                    (body.source_tier,body.published_on,body.effective_date,str(amendment_id)))
        if not cur.fetchone():
            raise HTTPException(404,"Amendment relation not found.")
    return {"amendment_id":str(amendment_id),"is_verified":True,
            "message":"Effective dates remain blank unless explicitly verified."}


@app.post("/api/admin/reindex-embeddings")
async def reindex_embeddings(x_admin_token:Optional[str]=Header(default=None),
                             batch_size:int=Query(50,ge=1,le=200)):
    require_admin(x_admin_token)
    if not os.getenv("OPENAI_API_KEY"):
        raise HTTPException(503,"Set OPENAI_API_KEY to enable vector indexing.")
    with connection() as conn,dict_cursor(conn) as cur:
        cur.execute("""SELECT v.version_id,v.content FROM law_versions v LEFT JOIN article_embeddings e USING(version_id)
                      WHERE v.is_verified=TRUE AND e.version_id IS NULL ORDER BY v.retrieved_at LIMIT %s""",(batch_size,))
        pending=rows(cur)
    indexed=0
    for item in pending:
        try:
            vector=await embed_text(item["content"])
        except httpx.HTTPError:
            logger.exception("Embedding failed for version %s",item["version_id"])
            continue
        if not vector:
            continue
        encoded="["+",".join(str(float(x)) for x in vector)+"]"
        with connection() as conn,dict_cursor(conn) as cur:
            cur.execute("""INSERT INTO article_embeddings(version_id,embedding,model)
                          VALUES (%s,%s::vector,%s) ON CONFLICT(version_id) DO NOTHING""",
                        (str(item["version_id"]),encoded,os.getenv("EMBEDDING_MODEL","text-embedding-3-small")))
        indexed+=1
    return {"indexed":indexed,"remaining_estimate":max(0,len(pending)-indexed)}
