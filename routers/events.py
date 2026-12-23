"""事件单：提交、列表、详情、签名/PDF 下载与删除接口。"""

from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import FileResponse

from configs.config import SIGNATURE_KINDS
from core.db import get_conn
from core.schemas import EventCreate
from core.security import (
    check_record_access,
    issue_download_token,
    require_admin,
)
from core.storage import (
    archive_pdf_path,
    cleanup_files,
    event_row_to_dict,
    next_number,
    resolve_pdf_path,
    save_signature,
    signature_path,
)
from services import generate_event_pdf
from services.notify import notify_submission

router = APIRouter(prefix="/api", tags=["事件单"])


@router.post("/events", status_code=status.HTTP_201_CREATED)
def create_event(payload: EventCreate):
    data = payload.model_dump()
    signature_inputs = {
        "applicant": data.pop("applicant_signature"),
        "dept": data.pop("dept_head_signature"),
    }
    created_at = datetime.now().isoformat(timespec="seconds")
    prefix = f"SJ{datetime.now().strftime('%Y%m%d')}-"

    with get_conn() as conn:
        event_no = next_number(conn, "event_applications", "event_no", prefix)
        saved_signatures = {
            kind: save_signature(data_url, event_no, kind)
            for kind, data_url in signature_inputs.items()
        }
        cursor = conn.execute(
            """
            INSERT INTO event_applications
                (event_no, name, phone, department, apply_date, remark,
                 applicant_signature_path, dept_signature_path, status, pdf_path, created_at)
            VALUES
                (:event_no, :name, :phone, :department, :apply_date, :remark,
                 :applicant_signature_path, :dept_signature_path, '已提交', '', :created_at)
            """,
            {
                **data,
                "event_no": event_no,
                "created_at": created_at,
                "applicant_signature_path": saved_signatures["applicant"],
                "dept_signature_path": saved_signatures["dept"],
            },
        )
        record_id = cursor.lastrowid
        row = conn.execute(
            "SELECT * FROM event_applications WHERE id = ?", (record_id,)
        ).fetchone()

    record = dict(row)
    for kind in SIGNATURE_KINDS:
        column = f"{kind}_signature_path"
        record[column] = str(signature_path(row, kind, "event_no")) if row[column] else ""

    try:
        generate_event_pdf(record, archive_pdf_path(event_no))
    except Exception as exc:
        with get_conn() as conn:
            conn.execute("DELETE FROM event_applications WHERE id = ?", (record_id,))
        cleanup_files(signature_path(row, kind, "event_no") for kind in SIGNATURE_KINDS)
        raise HTTPException(status_code=500, detail=f"事件单 PDF 归档生成失败：{exc}") from exc

    with get_conn() as conn:
        conn.execute(
            "UPDATE event_applications SET pdf_path = ? WHERE id = ?",
            (f"archives/{event_no}.pdf", record_id),
        )
        final_row = conn.execute(
            "SELECT * FROM event_applications WHERE id = ?", (record_id,)
        ).fetchone()

    result = event_row_to_dict(final_row)
    result["download_token"] = issue_download_token("event", record_id)
    notify_submission(
        "event",
        result["event_no"],
        result["created_at"],
        {
            "name": result.get("name", ""),
            "department": result.get("department", ""),
            "phone": result.get("phone", ""),
            "apply_date": result.get("apply_date", ""),
            "remark": result.get("remark", ""),
        },
    )
    return result


@router.get("/events")
def list_events(
    keyword: str = Query("", description="姓名/编号/科室/备注关键字"),
    department: str = Query("", description="科室筛选"),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    _: None = Depends(require_admin),
):
    conditions = []
    params = []
    if keyword:
        like = f"%{keyword}%"
        conditions.append("(name LIKE ? OR event_no LIKE ? OR department LIKE ? OR remark LIKE ?)")
        params.extend([like, like, like, like])
    if department:
        conditions.append("department = ?")
        params.append(department)

    where_sql = " WHERE " + " AND ".join(conditions) if conditions else ""
    with get_conn() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) AS count FROM event_applications{where_sql}", params
        ).fetchone()["count"]
        rows = conn.execute(
            f"SELECT * FROM event_applications{where_sql} "
            "ORDER BY id DESC LIMIT ? OFFSET ?",
            (*params, page_size, (page - 1) * page_size),
        ).fetchall()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [event_row_to_dict(row) for row in rows],
    }


@router.get("/events/{record_id}")
def get_event(record_id: int, _: None = Depends(require_admin)):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM event_applications WHERE id = ?", (record_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="事件单不存在")
    return event_row_to_dict(row)


@router.get("/events/{record_id}/signature/{kind}")
def get_event_signature(
    record_id: int,
    kind: str,
    authorization: str | None = Header(default=None),
    token: str = Query("", description="管理员令牌"),
):
    check_record_access(token, authorization, "event", record_id)
    if kind not in SIGNATURE_KINDS:
        raise HTTPException(status_code=404, detail="签名类型不存在")
    with get_conn() as conn:
        row = conn.execute(
            f"SELECT event_no, {kind}_signature_path "
            "FROM event_applications WHERE id = ?",
            (record_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="事件单不存在")
    if not row[f"{kind}_signature_path"]:
        raise HTTPException(status_code=404, detail="该事件单没有签名图片")

    path = signature_path(row, kind, "event_no")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="签名图片不存在")

    media_type = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return FileResponse(
        path=str(path),
        media_type=media_type,
        filename=f"{row['event_no']}_{kind}{path.suffix}",
    )


@router.get("/events/{record_id}/pdf")
def download_event_pdf(
    record_id: int,
    authorization: str | None = Header(default=None),
    token: str = Query("", description="提交成功后的一次性下载令牌"),
):
    check_record_access(token, authorization, "event", record_id)
    with get_conn() as conn:
        row = conn.execute(
            "SELECT event_no, pdf_path FROM event_applications WHERE id = ?",
            (record_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="事件单不存在")

    pdf_path = resolve_pdf_path(row["pdf_path"], row["event_no"])
    if not pdf_path.is_file():
        raise HTTPException(status_code=404, detail="PDF 归档文件不存在")

    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=f"{row['event_no']}.pdf",
    )


@router.delete("/events/{record_id}")
def delete_event(record_id: int, _: None = Depends(require_admin)):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM event_applications WHERE id = ?", (record_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="事件单不存在")
        conn.execute("DELETE FROM event_applications WHERE id = ?", (record_id,))

    paths = [resolve_pdf_path(row["pdf_path"] or "", row["event_no"])]
    paths.extend(signature_path(row, kind, "event_no") for kind in SIGNATURE_KINDS)
    cleanup_files(paths)
    return {"success": True}
