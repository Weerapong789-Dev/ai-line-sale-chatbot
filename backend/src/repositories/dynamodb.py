"""repositories/dynamodb.py — shared DynamoDB helpers."""

from __future__ import annotations

from functools import cache
from typing import Any

import boto3


@cache
def table(name: str):
    """Return a cached boto3 ``Table`` resource (reused across warm Lambda invocations)."""
    return boto3.resource("dynamodb").Table(name)


def query_all(tbl, max_items: int | None = None, **kwargs: Any) -> list[dict]:
    """
    Run ``Query`` and follow ``LastEvaluatedKey`` until every page is read,
    or until ``max_items`` items were collected (a single page stops at 1 MB).
    """
    items: list[dict] = []
    while True:
        resp = tbl.query(**kwargs)
        items.extend(resp.get("Items", []))
        if max_items is not None and len(items) >= max_items:
            return items[:max_items]
        last = resp.get("LastEvaluatedKey")
        if not last:
            return items
        kwargs["ExclusiveStartKey"] = last


def scan_all(tbl, **kwargs: Any) -> list[dict]:
    """Run ``Scan`` and follow ``LastEvaluatedKey`` (a single page stops at 1 MB)."""
    items: list[dict] = []
    while True:
        resp = tbl.scan(**kwargs)
        items.extend(resp.get("Items", []))
        last = resp.get("LastEvaluatedKey")
        if not last:
            return items
        kwargs["ExclusiveStartKey"] = last
