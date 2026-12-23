"""首页统计：最近一周的工号申请量与事件单量（公开，访客可查看）。"""

from datetime import date, timedelta

from fastapi import APIRouter

from core.db import get_conn

router = APIRouter(prefix="/api", tags=["统计"])


def _daily_counts(table: str, start_day: date) -> dict[str, int]:
    """按自然日统计指定表的记录数，返回 {日期字符串: 数量}。"""
    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT DATE(created_at) AS day, COUNT(*) AS count
            FROM {table}
            WHERE created_at >= ?
            GROUP BY DATE(created_at)
            """,
            (start_day.isoformat(),),
        ).fetchall()
    return {str(row["day"]): int(row["count"]) for row in rows}


@router.get("/stats/overview")
def stats_overview(days: int = 7):
    """返回最近 N 天每天的工号申请量与事件单量。

    days 限制在 1~31，默认 7；日期从早到晚排列，缺失日期补 0。
    """
    span = max(1, min(days, 31))
    today = date.today()
    day_list = [today - timedelta(days=offset) for offset in range(span - 1, -1, -1)]
    start_day = day_list[0]

    app_counts = _daily_counts("work_number_applications", start_day)
    event_counts = _daily_counts("event_applications", start_day)

    labels = [day.strftime("%m-%d") for day in day_list]
    dates = [day.isoformat() for day in day_list]
    applications = [app_counts.get(day.isoformat(), 0) for day in day_list]
    events = [event_counts.get(day.isoformat(), 0) for day in day_list]

    return {
        "dates": dates,
        "labels": labels,
        "applications": applications,
        "events": events,
        "total_applications": sum(applications),
        "total_events": sum(events),
        "days": span,
    }
