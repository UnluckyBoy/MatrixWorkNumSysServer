"""多级审核：专属链接校验、待审列表、逐级通过/退回与终审 PDF 归档。"""

import base64
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status

from configs.config import (
    REVIEW_BASE_URL,
    REVIEW_LEVELS,
    REVIEW_LEVEL_ORDER,
    SIGNATURE_KINDS,
    STATUS_COMPLETED,
    STATUS_PENDING_TEMPLATE,
    STATUS_RETURNED_TEMPLATE,
)
from core.db import get_conn
from core.schemas import ReviewAction
from core.security import issue_review_token, require_admin, require_review_level
from core.storage import (
    application_row_to_dict,
    archive_pdf_path,
    event_row_to_dict,
    signature_path,
)
from services import generate_event_pdf, generate_pdf

router = APIRouter(prefix="/api/review", tags=["多级审核"])

# 记录类型 -> 表/编号字段/序列化/生成器
RESOURCE = {
    "application": {
        "table": "work_number_applications",
        "number_field": "app_no",
        "serialize": application_row_to_dict,
        "generate": generate_pdf,
    },
    "event": {
        "table": "event_applications",
        "number_field": "event_no",
        "serialize": event_row_to_dict,
        "generate": generate_event_pdf,
    },
}

# 审核层级 -> 签名字段名
REVIEW_SIGNATURE_COLUMNS = {level: f"{level}_signature_path" for level in REVIEW_LEVEL_ORDER}


def _resource(record_type: str) -> dict:
    conf = RESOURCE.get(record_type)
    if not conf:
        raise HTTPException(status_code=404, detail="未知记录类型")
    return conf


def _data_url(path: Path) -> str:
    """把签名图片读成 data URL，供审核页直接展示（无需额外鉴权）。"""
    if not path or not path.is_file():
        return ""
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


@router.get("/links")
def review_links(_: None = Depends(require_admin)):
    """生成三级审核专属链接（管理员调用后分发给各级审核人）。"""
    base = REVIEW_BASE_URL.rstrip("/")
    return {
        level: {
            "level": level,
            "name": name,
            "url": f"{base}/?review={level}&token={issue_review_token(level)}",
        }
        for level, name in REVIEW_LEVELS.items()
    }


@router.get("/levels")
def review_levels():
    """公开的层级名称表，供审核页展示。"""
    return REVIEW_LEVELS


@router.get("/pending/{record_type}/{level}")
def pending_list(
    record_type: str,
    level: str,
    token: str = Query("", description="该层级的审核专属令牌"),
):
    require_review_level(token, level)
    conf = _resource(record_type)
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT id, {conf['number_field']} AS no, name, department, status, "
            "current_level, created_at "
            f"FROM {conf['table']} WHERE current_level = ? ORDER BY id DESC",
            (level,),
        ).fetchall()
    return {"total": len(rows), "items": [dict(row) for row in rows]}


@router.get("/record/{record_type}/{level}/{record_id}")
def review_record(
    record_type: str,
    level: str,
    record_id: int,
    token: str = Query("", description="该层级的审核专属令牌"),
):
    require_review_level(token, level)
    conf = _resource(record_type)
    with get_conn() as conn:
        row = conn.execute(
            f"SELECT * FROM {conf['table']} WHERE id = ?", (record_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="记录不存在")
    if row["current_level"] != level:
        raise HTTPException(
            status_code=409,
            detail="该记录当前不在你的审核层级，可能已被其他层级处理",
        )

    result = conf["serialize"](row)
    number = row[conf["number_field"]]
    # 各级签名的 data URL，供审核页直接展示
    signatures = {}
    for kind in ("applicant", *REVIEW_LEVEL_ORDER):
        column = f"{kind}_signature_path"
        signatures[kind] = _data_url(signature_path(row, kind, conf["number_field"])) if row[column] else ""

    with get_conn() as conn:
        logs = conn.execute(
            "SELECT level, action, note, created_at FROM approval_logs "
            "WHERE record_type = ? AND record_id = ? ORDER BY id ASC",
            (record_type, record_id),
        ).fetchall()

    result["signatures"] = signatures
    result["approval_logs"] = [dict(log) for log in logs]
    result["review_level_name"] = REVIEW_LEVELS[level]
    return result


@router.post("/action/{record_type}/{level}/{record_id}")
def review_action(
    record_type: str,
    level: str,
    record_id: int,
    payload: ReviewAction,
    token: str = Query("", description="该层级的审核专属令牌"),
):
    """执行通过或退回。通过则流转到下一级，终审通过后生成 PDF；退回则回到上一级重签。"""
    require_review_level(token, level)
    conf = _resource(record_type)

    with get_conn() as conn:
        row = conn.execute(
            f"SELECT * FROM {conf['table']} WHERE id = ?", (record_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="记录不存在")
        if row["current_level"] != level:
            raise HTTPException(
                status_code=409,
                detail="该记录当前不在你的审核层级，请刷新后重试",
            )

        number = row[conf["number_field"]]
        now = datetime.now().isoformat(timespec="seconds")
        idx = REVIEW_LEVEL_ORDER.index(level)

        if payload.action == "approve":
            # 通过：保存本级签名，流转到下一级
            signature_column = REVIEW_SIGNATURE_COLUMNS[level]
            if not payload.signature:
                raise HTTPException(status_code=400, detail="请提供审核人签名")
            from core.storage import save_signature

            signature_saved = save_signature(payload.signature, number, level)

            if idx == len(REVIEW_LEVEL_ORDER) - 1:
                # 终审通过：状态完成，current_level = done
                next_level = "done"
                next_status = STATUS_COMPLETED
            else:
                next_level = REVIEW_LEVEL_ORDER[idx + 1]
                next_status = STATUS_PENDING_TEMPLATE.format(
                    level_name=REVIEW_LEVELS[next_level]
                )

            conn.execute(
                f"UPDATE {conf['table']} SET {signature_column} = ?, current_level = ?, "
                "status = ?, review_note = ?, updated_at = ? WHERE id = ?",
                (signature_saved, next_level, next_status, payload.note, now, record_id),
            )
            conn.execute(
                "INSERT INTO approval_logs "
                "(record_type, record_id, level, action, note, signature_path, created_at) "
                "VALUES (?, ?, ?, 'approve', ?, ?, ?)",
                (record_type, record_id, level, payload.note, signature_saved, now),
            )
            final_row = conn.execute(
                f"SELECT * FROM {conf['table']} WHERE id = ?", (record_id,)
            ).fetchone()

        else:
            # 退回：回到上一级重签，清空上一级及之后的所有审核签名
            prev_idx = max(idx - 1, 0)
            prev_level = REVIEW_LEVEL_ORDER[prev_idx]
            cleared = {}
            for clear_level in REVIEW_LEVEL_ORDER[prev_idx:]:
                cleared[f"{clear_level}_signature_path"] = ""

            signature_saved = ""
            if payload.signature:
                from core.storage import save_signature

                signature_saved = save_signature(payload.signature, number, level)

            set_clause = ", ".join(f"{col} = ?" for col in cleared)
            conn.execute(
                f"UPDATE {conf['table']} SET {set_clause}, current_level = ?, status = ?, "
                "review_note = ?, updated_at = ? WHERE id = ?",
                (
                    *cleared.values(),
                    prev_level,
                    STATUS_RETURNED_TEMPLATE.format(level_name=REVIEW_LEVELS[prev_level]),
                    payload.note,
                    now,
                    record_id,
                ),
            )
            conn.execute(
                "INSERT INTO approval_logs "
                "(record_type, record_id, level, action, note, signature_path, created_at) "
                "VALUES (?, ?, ?, 'return', ?, ?, ?)",
                (record_type, record_id, level, payload.note, signature_saved, now),
            )
            final_row = conn.execute(
                f"SELECT * FROM {conf['table']} WHERE id = ?", (record_id,)
            ).fetchone()

    # 终审通过后生成 PDF（放在事务外，与原有提交逻辑一致）
    if payload.action == "approve" and final_row["current_level"] == "done":
        record = dict(final_row)
        for kind in SIGNATURE_KINDS:
            column = f"{kind}_signature_path"
            record[column] = (
                str(signature_path(final_row, kind, conf["number_field"]))
                if final_row[column]
                else ""
            )
        try:
            conf["generate"](record, archive_pdf_path(number))
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"PDF 归档生成失败：{exc}") from exc
        with get_conn() as conn:
            conn.execute(
                f"UPDATE {conf['table']} SET pdf_path = ? WHERE id = ?",
                (f"archives/{number}.pdf", record_id),
            )
            final_row = conn.execute(
                f"SELECT * FROM {conf['table']} WHERE id = ?", (record_id,)
            ).fetchone()

    result = conf["serialize"](final_row)
    result["message"] = (
        "审核通过，流程已完成，PDF 已归档"
        if final_row["current_level"] == "done"
        else (
            "已退回上一级重签"
            if payload.action == "return"
            else "审核通过，已流转到下一级"
        )
    )
    return result
