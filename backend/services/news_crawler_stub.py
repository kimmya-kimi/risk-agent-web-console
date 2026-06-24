from __future__ import annotations


def crawler_status() -> dict:
    return {
        "status": "not_connected",
        "message": "新闻爬取尚未接入。当前 Market Event Store 支持手工录入，后续可接入官方公告、交易中心新闻、北极星等来源。",
    }
