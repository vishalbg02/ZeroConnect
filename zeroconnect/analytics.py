"""Analytics queries and transparent rule-based insights."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from .db import Database


def overview(db: Database) -> dict[str, Any]:
    return db.overview_metrics()


def snapshot(db: Database, days: int | None = None) -> dict[str, Any]:
    if days is not None and (type(days) is not int or not 1 <= days <= 3650):
        raise ValueError("Choose a range between 1 and 3650 days.")
    since = "" if days is None else (datetime.now(timezone.utc).date() - timedelta(days=days - 1)).isoformat()
    return db.analytics_snapshot(since)


def transfer_status_distribution(db: Database) -> list[dict[str, Any]]:
    rows = db.list_transfers(limit=10000)
    counts = Counter(row.get("status", "unknown") for row in rows)
    return [{"status": status, "count": count} for status, count in sorted(counts.items())]


def transfer_size_distribution(db: Database) -> list[dict[str, Any]]:
    return [{"transfer_id": row["transfer_id"], "filename": row["filename"], "size": row["size"], "status": row["status"]} for row in db.list_transfers(limit=10000)]


def throughput_summary(db: Database) -> dict[str, float | int]:
    rows = [row for row in db.list_transfers(limit=10000) if row.get("status") == "completed"]
    speeds = [float(row["average_bps"]) for row in rows if row.get("average_bps") is not None]
    return {"completed_count": len(rows), "average_bps": sum(speeds) / len(speeds) if speeds else 0.0, "max_bps": max(speeds) if speeds else 0.0}


def insights(db: Database) -> list[str]:
    metrics = db.overview_metrics()
    results: list[str] = []
    finalized = metrics["successful_transfers"] + metrics["failed_transfers"]
    if finalized == 0:
        return ["Complete a file transfer to unlock performance insights."]
    success_rate = metrics["successful_transfers"] / finalized
    if success_rate == 1:
        results.append("All recorded transfers completed successfully.")
    elif success_rate < 0.8:
        results.append("Transfer failures are above 20 percent. Review peer reachability and firewall settings.")
    else:
        results.append("Most recorded transfers completed successfully.")
    if metrics["average_bps"] > 0:
        results.append(f"Average completed-transfer throughput is {metrics['average_bps'] / 1_000_000:.2f} MB/s.")
    return results
