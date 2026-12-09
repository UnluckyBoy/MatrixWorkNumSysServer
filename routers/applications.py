"""工号申请：提交、列表、详情、签名/PDF 下载与删除接口。"""

from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import FileResponse

from configs.config import SIGNATURE_KINDS, STATUS_PENDING_TEMPLATE
from core.db import get_conn
from core.schemas import ApplicationCreate
from core.security import check_record_access, require_admin
from core.storage import (
    application_row_to_dict,
    cleanup_files,
    next_number,
    resolve_pdf_path,
    save_signature,
    signature_path,
)

router = APIRouter(prefix="/api", tags=["工号申请"])


@router.post("/applications", status_code=status.HTTP_201_CREATED)
def create_application(payload: ApplicationCreate):
    data = payload.model_dump()
    applicant_signature = data.pop("applicant_signature")
    created_at = datetime.now().isoformat(timespec="seconds")
    prefix = f"GH{datetime.now().strftime('%Y%m%d')}-"
    initial_status = STATUS_PENDING_TEMPLATE.format(level_name="科室负责人")

    with get_conn() as conn:
        app_no = next_number(conn, "work_number_applications", "app_no", prefix)
        applicant_signature_path = save_signature(applicant_signature, app_no, "applicant")
        cursor = conn.execute(
            """
            INSERT INTO work_number_applications
                (app_no, name, gender, id_card, department, position, title,
                 education, phone, email, hire_date, license_no, sign_date,
                 applicant_signature_path, current_level, status, review_note,
                 pdf_path, created_at, updated_at)
            VALUES
                (:app_no, :name, :gender, :id_card, :department, :position, :title,
                 :education, :phone, :email, :hire_date, :license_no, :sign_date,
                 :applicant_signature_path, 'dept', :status, '',
                 '', :created_at, :created_at)
            """,
            {
                **data,
                "app_no": app_no,
                "created_at": created_at,
                "status": initial_status,
                "applicant_signature_path": applicant_signature_path,
            },
        )
        record_id = cursor.lastrowid
        final_row = conn.execute(
            "SELECT * FROM work_number_applications WHERE id = ?", (record_id,)
        ).fetchone()

    result = application_row_to_dict(final_row)
    return result


@router.get("/applications")
def list_applications(
    keyword: str = Query("", description="姓名/编号/科室/岗位关键字"),
    department: str = Query("", description="科室筛选"),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    _: None = Depends(require_admin),
):
    conditions = []
    params = []
    if keyword:
        like = f"%{keyword}%"
        conditions.append(
            "(name LIKE ? OR app_no LIKE ? OR department LIKE ? OR position LIKE ?)"
        )
        params.extend([like, like, like, like])
    if department:
        conditions.append("department = ?")
        params.append(department)

    where_sql = " WHERE " + " AND ".join(conditions) if conditions else ""
    with get_conn() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) AS count FROM work_number_applications{where_sql}", params
        ).fetchone()["count"]
        rows = conn.execute(
            f"SELECT * FROM work_number_applications{where_sql} "
            "ORDER BY id DESC LIMIT ? OFFSET ?",
            (*params, page_size, (page - 1) * page_size),
        ).fetchall()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [application_row_to_dict(row, mask_id=True) for row in rows],
    }


@router.get("/departments", dependencies=[Depends(require_admin)])
def list_departments():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT department FROM work_number_applications ORDER BY department"
        ).fetchall()
    return [row["department"] for row in rows if row["department"]]


@router.get("/applications/{record_id}")
def get_application(record_id: int, _: None = Depends(require_admin)):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM work_number_applications WHERE id = ?", (record_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="申请记录不存在")
    return application_row_to_dict(row)


@router.get("/applications/{record_id}/signature/{kind}")
def get_signature(
    record_id: int,
    kind: str,
    authorization: str | None = Header(default=None),
    token: str = Query("", description="管理员令牌"),
):
    check_record_access(token, authorization, "application", record_id)
    if kind not in SIGNATURE_KINDS:
        raise HTTPException(status_code=404, detail="签名类型不存在")
    with get_conn() as conn:
        row = conn.execute(
            f"SELECT app_no, {kind}_signature_path "
            "FROM work_number_applications WHERE id = ?",
            (record_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="申请记录不存在")
    if not row[f"{kind}_signature_path"]:
        raise HTTPException(status_code=404, detail="该记录没有签名图片")

    path = signature_path(row, kind, "app_no")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="签名图片不存在")

    media_type = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return FileResponse(
        path=str(path),
        media_type=media_type,
        filename=f"{row['app_no']}_{kind}{path.suffix}",
    )


@router.get("/applications/{record_id}/pdf")
def download_pdf(
    record_id: int,
    authorization: str | None = Header(default=None),
    token: str = Query("", description="提交成功后的一次性下载令牌"),
):
    check_record_access(token, authorization, "application", record_id)
    with get_conn() as conn:
        row = conn.execute(
            "SELECT app_no, pdf_path, current_level FROM work_number_applications WHERE id = ?",
            (record_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="申请记录不存在")
    if row["current_level"] != "done":
        raise HTTPException(status_code=409, detail="审核流程尚未完成，PDF 尚未生成")

    pdf_path = resolve_pdf_path(row["pdf_path"], row["app_no"])
    if not pdf_path.is_file():
        raise HTTPException(status_code=404, detail="PDF 归档文件不存在")

    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=f"{row['app_no']}.pdf",
    )


@router.delete("/applications/{record_id}")
def delete_application(record_id: int, _: None = Depends(require_admin)):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM work_number_applications WHERE id = ?", (record_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="申请记录不存在")
        conn.execute("DELETE FROM work_number_applications WHERE id = ?", (record_id,))

    paths = [resolve_pdf_path(row["pdf_path"] or "", row["app_no"])]
    paths.extend(signature_path(row, kind, "app_no") for kind in SIGNATURE_KINDS)
    cleanup_files(paths)
    return {"success": True}
