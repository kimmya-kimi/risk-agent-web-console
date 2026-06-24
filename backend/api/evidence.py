from __future__ import annotations

from fastapi import APIRouter, Body, HTTPException, Query

from services import attribution_evaluator, evidence_store, news_crawler, rule_crawler

router = APIRouter(prefix="/api/evidence", tags=["evidence"])


@router.post("/rules/import")
def import_rule(payload: dict = Body(...)) -> dict:
    if payload.get("file_path"):
        return rule_crawler.import_rule_from_text_file(
            str(payload.get("file_path")),
            payload.get("metadata") if isinstance(payload.get("metadata"), dict) else payload,
        )
    return rule_crawler.import_rule_record(payload)


@router.post("/news/import")
def import_news(payload: dict = Body(...)) -> dict:
    if payload.get("file_path"):
        return news_crawler.import_news_from_text_file(
            str(payload.get("file_path")),
            payload.get("metadata") if isinstance(payload.get("metadata"), dict) else payload,
        )
    return news_crawler.import_news_event(payload)


@router.post("/news/crawl")
def crawl_news(payload: dict | None = Body(default=None)) -> dict:
    return news_crawler.crawl_news_sources(filters=payload or {})


@router.get("/news")
def list_news(
    province: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    keyword: str | None = None,
    event_type: str | None = None,
    factor: str | None = None,
    importance: str | None = None,
    verified_status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict:
    return evidence_store.list_news_events(
        {
            "province": province,
            "start_date": start_date,
            "end_date": end_date,
            "keyword": keyword,
            "event_type": event_type,
            "factor": factor,
            "importance": importance,
            "verified_status": verified_status,
            "limit": limit,
        }
    )


@router.get("/news/{news_id}")
def get_news(news_id: str) -> dict:
    record = evidence_store.get_news_event(news_id)
    if not record:
        raise HTTPException(status_code=404, detail="news event not found")
    return record


@router.patch("/news/{news_id}")
def patch_news(news_id: str, payload: dict = Body(...)) -> dict:
    result = evidence_store.update_news_event(news_id, payload)
    if not result.get("updated"):
        raise HTTPException(status_code=404, detail=result.get("error") or "news event not found")
    return result


@router.get("/search")
def search_evidence(
    province: str | None = None,
    market_type: str | None = None,
    keyword: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    event_type: str | None = None,
    source_type: str | None = None,
    factor: str | None = None,
    importance: str | None = None,
    verified_status: str | None = None,
) -> dict:
    return evidence_store.search_evidence(
        {
            "province": province,
            "market_type": market_type,
            "keyword": keyword,
            "start_date": start_date,
            "end_date": end_date,
            "event_type": event_type,
            "source_type": source_type,
            "factor": factor,
            "importance": importance,
            "verified_status": verified_status,
        }
    )


@router.get("/context")
def evidence_context(
    province: str,
    start_date: str,
    end_date: str,
    factors: str | None = None,
    factor: str | None = None,
) -> dict:
    factor_value = factors or factor
    return evidence_store.evidence_context(
        {
            "province": province,
            "start_date": start_date,
            "end_date": end_date,
            "factor": factor_value,
        }
    )


@router.post("/link-to-hypothesis")
def link_to_hypothesis(payload: dict = Body(...)) -> dict:
    return evidence_store.link_to_hypothesis(payload)


@router.get("/crawler/status")
def crawler_status() -> dict:
    return {
        "rule_crawler": rule_crawler.crawl_rule_sources(),
        "news_crawler": news_crawler.crawler_status(),
    }


@router.post("/hypothesis/precheck")
def hypothesis_precheck(payload: dict = Body(...)) -> dict:
    return attribution_evaluator.precheck_hypothesis_evidence(payload)


@router.post("/validation/evaluate")
def evaluate_validation(payload: dict = Body(...)) -> dict:
    hypothesis = payload.get("hypothesis") if isinstance(payload.get("hypothesis"), dict) else {}
    backtest_result = payload.get("backtest_result") if isinstance(payload.get("backtest_result"), dict) else payload
    result = attribution_evaluator.evaluate_validation_result(hypothesis, backtest_result)
    evidence_store.save_attribution_validation_result(result)
    return result
