"""Idempotently import source-linked citizen data into reviewable DB records.

Nothing imported here is marked legally verified. The malformed preamble in
the upstream JSONL is quarantined by line number; the source file is untouched.
"""
import hashlib
import json
from pathlib import Path

from api.db import connection, dict_cursor, one

SEED = Path(__file__).resolve().parents[1] / "Datasets" / "egypt_citizen_law_seed.jsonl"


def source_tier(source_type: str) -> str:
    label = (source_type or "").lower()
    if any(token in label for token in ("official", "government", "gazette", "agency", "primary")):
        return "government"
    if "secondary" in label or "repository" in label:
        return "secondary"
    return "unclassified"


def ensure_law(cur, law: dict, source_url: str):
    number, year = str(law["law_number"]), int(law["year"])
    cur.execute("""INSERT INTO laws(law_number,year,title,category,status,source_url,text_status)
        VALUES (%s,%s,%s,'قانون','غير متحقق',%s,'unverified')
        ON CONFLICT(law_number,year) DO NOTHING""",
        (number, year, law["title"], source_url))
    cur.execute("SELECT law_id FROM laws WHERE law_number=%s AND year=%s", (number, year))
    return one(cur)["law_id"]


def import_seed(path: Path = SEED) -> dict:
    stats = {"records_seen": 0, "article_versions_added": 0,
             "procedures_added": 0, "quarantined_lines": 0}
    run_id = "seed-import:" + hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    with connection() as conn, dict_cursor(conn) as cur, path.open(encoding="utf-8") as stream:
        for line_number, raw_line in enumerate(stream, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise ValueError("record is not an object")
            except (json.JSONDecodeError, ValueError) as exc:
                stats["quarantined_lines"] += 1
                cur.execute("""INSERT INTO data_quality_results(run_id,check_name,passed,details)
                    VALUES (%s,'seed_jsonl_parse',FALSE,%s::jsonb) ON CONFLICT DO NOTHING""",
                    (run_id, json.dumps({"line": line_number, "error": str(exc)[:200]}, ensure_ascii=False)))
                continue

            stats["records_seen"] += 1
            record_type = record.get("record_type")
            source_url = record.get("source_url")
            if not isinstance(source_url, str) or not source_url.startswith(("http://", "https://")):
                cur.execute("""INSERT INTO data_quality_results(run_id,check_name,passed,details)
                    VALUES (%s,'seed_source_url',FALSE,%s::jsonb) ON CONFLICT DO NOTHING""",
                    (run_id, json.dumps({"line": line_number, "record_id": record.get("record_id")}, ensure_ascii=False)))
                continue

            if record_type == "legal_article":
                required = (record.get("law_number"), record.get("year"),
                            record.get("law_title"), record.get("article_number"), record.get("text_ar"))
                if not all(required):
                    cur.execute("""INSERT INTO data_quality_results(run_id,check_name,passed,details)
                        VALUES (%s,'seed_article_fields',FALSE,%s::jsonb) ON CONFLICT DO NOTHING""",
                        (run_id, json.dumps({"line": line_number, "record_id": record.get("record_id")}, ensure_ascii=False)))
                    continue
                law_id = ensure_law(cur,{"law_number":record["law_number"],"year":record["year"],
                                         "title":record["law_title"]},source_url)
                article_number, content = str(record["article_number"]), str(record["text_ar"])
                cur.execute("""INSERT INTO articles(law_id,article_number,content)
                    VALUES (%s,%s,%s) ON CONFLICT(law_id,article_number) DO NOTHING""",
                    (law_id, article_number, content))
                digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
                cur.execute("""INSERT INTO law_versions(law_id,article_number,version_label,source_url,
                    source_tier,record_id,source_name,corroborating_source_url,text_status,currentness_note,retrieved_on,
                    content,content_sha256,is_verified)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,FALSE)
                    ON CONFLICT DO NOTHING""",
                    (law_id, article_number, "seed:" + str(record.get("record_id") or digest),
                     source_url, source_tier(record.get("source_type")), record.get("record_id"),
                     record.get("source_name"), record.get("corroborating_source_url"),
                     record.get("text_status", "unverified"), record.get("currentness_note"),record.get("retrieved_on"),
                     content, digest))
                stats["article_versions_added"] += cur.rowcount
            elif record_type == "legislation_relationship":
                amending, primary = record.get("amending_law"), record.get("primary_law")
                if not all(isinstance(x,dict) and x.get("law_number") and x.get("year") and x.get("title")
                           for x in (amending,primary)):
                    cur.execute("""INSERT INTO data_quality_results(run_id,check_name,passed,details)
                        VALUES (%s,'seed_amendment_link',FALSE,%s::jsonb) ON CONFLICT DO NOTHING""",
                        (run_id,json.dumps({"line":line_number,"record_id":record.get("record_id")},ensure_ascii=False)))
                    continue
                amending_id=ensure_law(cur,amending,None)
                primary_id=ensure_law(cur,primary,None)
                cur.execute("""INSERT INTO law_amendments(amended_law_id,amending_law_id,relationship,
                    change_type,source_url,source_tier,record_id,source_name,text_status,currentness_note,
                    evidence_note,is_verified)
                    VALUES (%s,%s,'amends','amends',%s,%s,%s,%s,%s,%s,%s,FALSE)
                    ON CONFLICT(amended_law_id,amending_law_id,relationship) DO NOTHING""",
                    (primary_id,amending_id,source_url,source_tier(record.get("source_type")),
                     record.get("record_id"),record.get("source_name"),record.get("text_status","unverified"),
                     record.get("currentness_note"),record.get("effect_ar")))
            elif record_type in {"citizen_pathway", "official_service_guidance"}:
                steps = record.get("steps_ar") or ([record["text_ar"]] if record.get("text_ar") else None)
                title = record.get("user_goal") or record.get("service_name") or record.get("law_title")
                if not isinstance(steps, list) or not steps or not title:
                    cur.execute("""INSERT INTO data_quality_results(run_id,check_name,passed,details)
                        VALUES (%s,'seed_procedure_fields',FALSE,%s::jsonb) ON CONFLICT DO NOTHING""",
                        (run_id, json.dumps({"line": line_number, "record_id": record.get("record_id")}, ensure_ascii=False)))
                    continue
                cur.execute("""SELECT procedure_id FROM legal_procedures
                    WHERE title=%s AND source_url=%s""", (title, source_url))
                if one(cur):
                    continue
                cur.execute("""INSERT INTO legal_procedures(title,topic,steps,source_url,source_tier,
                    currentness_note,is_verified)
                    VALUES (%s,%s,%s::jsonb,%s,%s,%s,FALSE)""",
                    (title, record.get("domain", "إرشادات خدمات"),
                     json.dumps(steps, ensure_ascii=False), source_url,
                     source_tier(record.get("source_type")), record.get("currentness_note")))
                stats["procedures_added"] += 1
    return stats


if __name__ == "__main__":
    print(json.dumps(import_seed(), ensure_ascii=False, indent=2))
