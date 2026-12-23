"""工号申请：提交、列表、详情、签名/PDF 下载与删除接口。"""

from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import FileResponse

from configs.config import SIGNATURE_KINDS
from core.db import get_conn
from core.schemas import ApplicationCreate
from core.security import check_record_access, issue_download_token, require_admin
from core.storage import (
    application_row_to_dict,
    archive_pdf_path,
    cleanup_files,
    next_number,
    resolve_pdf_path,
    save_signature,
    signature_path,
)
from services import generate_pdf
from services.notify import notify_submission

router = APIRouter(prefix="/api", tags=["工号申请"])


@router.post("/applications", status_code=status.HTTP_201_CREATED)
def create_application(payload: ApplicationCreate):
    data = payload.model_dump()
    signature_inputs = {
        "applicant": data.pop("applicant_signature"),
        "dept": data.pop("dept_head_signature"),
    }
    created_at = datetime.now().isoformat(timespec="seconds")
    prefix = f"GH{datetime.now().strftime('%Y%m%d')}-"

    with get_conn() as conn:
        app_no = next_number(conn, "work_number_applications", "app_no", prefix)
        saved_signatures = {
            kind: save_signature(data_url, app_no, kind)
            for kind, data_url in signature_inputs.items()
        }
        cursor = conn.execute(
            """
            INSERT INTO work_number_applications
                (app_no, name, gender, id_card, department, position, title,
                 education, phone, email, hire_date, license_no, sign_date,
                 applicant_signature_path, dept_signature_path, status,
                 pdf_path, created_at)
            VALUES
                (:app_no, :name, :gender, :id_card, :department, :position, :title,
                 :education, :phone, :email, :hire_date, :license_no, :sign_date,
                 :applicant_signature_path, :dept_signature_path, '已提交',
                 '', :created_at)
            """,
            {
                **data,
                "app_no": app_no,
                "created_at": created_at,
                "applicant_signature_path": saved_signatures["applicant"],
                "dept_signature_path": saved_signatures["dept"],
            },
        )
        record_id = cursor.lastrowid
        row = conn.execute(
            "SELECT * FROM work_number_applications WHERE id = ?", (record_id,)
        ).fetchone()

    # PDF 生成器需要签名图片的绝对路径
    record = dict(row)
    for kind in SIGNATURE_KINDS:
        column = f"{kind}_signature_path"
        record[column] = str(signature_path(row, kind, "app_no")) if row[column] else ""

    try:
        generate_pdf(record, archive_pdf_path(app_no))
    except Exception as exc:
        with get_conn() as conn:
            conn.execute("DELETE FROM work_number_applications WHERE id = ?", (record_id,))
        cleanup_files(signature_path(row, kind, "app_no") for kind in SIGNATURE_KINDS)
        raise HTTPException(status_code=500, detail=f"PDF 归档生成失败：{exc}") from exc

    with get_conn() as conn:
        conn.execute(
            "UPDATE work_number_applications SET pdf_path = ? WHERE id = ?",
            (f"archives/{app_no}.pdf", record_id),
        )
        final_row = conn.execute(
            "SELECT * FROM work_number_applications WHERE id = ?", (record_id,)
        ).fetchone()

    result = application_row_to_dict(final_row)
    result["download_token"] = issue_download_token("application", record_id)
    notify_submission(
        "application",
        result["app_no"],
        result["created_at"],
        {
            "name": result.get("name", ""),
            "department": result.get("department", ""),
            "phone": result.get("phone", ""),
        },
    )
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
            "SELECT app_no, pdf_path FROM work_number_applications WHERE id = ?",
            (record_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="申请记录不存在")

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
