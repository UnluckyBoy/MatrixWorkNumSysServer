"""文件归档与记录序列化工具：签名图片、PDF 路径与列表输出。"""

import base64
import re
from pathlib import Path

from fastapi import HTTPException

from configs.config import ARCHIVES_DIR, BASE_DIR, SIGNATURE_DIR, SIGNATURE_KINDS

APPLICATION_FIELDS = [
    "app_no", "name", "gender", "id_card", "department", "position", "title",
    "education", "phone", "email", "hire_date", "license_no", "sign_date",
    "current_level", "status", "review_note", "pdf_path", "created_at", "updated_at",
]

EVENT_FIELDS = [
    "event_no", "name", "phone", "department", "apply_date", "remark",
    "current_level", "status", "review_note", "pdf_path", "created_at", "updated_at",
]

_DATA_URL_RE = re.compile(
    r"^data:(image/(?:png|jpeg|jpg));base64,(.+)$", re.IGNORECASE
)


def resolve_stored(stored_path: str, fallback: Path) -> Path:
    """兼容绝对路径与相对路径，保证项目迁移后仍能找到文件。"""
    if stored_path:
        candidate = Path(stored_path)
        if not candidate.is_absolute():
            candidate = BASE_DIR / candidate
        if candidate.is_file():
            return candidate
    return fallback


def resolve_pdf_path(stored_path: str, number: str) -> Path:
    return resolve_stored(stored_path, ARCHIVES_DIR / f"{number}.pdf")


def archive_pdf_path(number: str) -> Path:
    return ARCHIVES_DIR / f"{number}.pdf"


def signature_path(row, kind: str, number_field: str) -> Path:
    column = f"{kind}_signature_path"
    stored = row[column]
    fallback = SIGNATURE_DIR / f"{row[number_field]}_{kind}.png"
    return resolve_stored(stored, fallback) if stored else fallback


def save_signature(data_url: str, number: str, kind: str) -> str:
    """把前端传来的 base64 签名图片保存为文件，返回相对路径。"""
    label = SIGNATURE_KINDS[kind]
    if not data_url:
        raise HTTPException(status_code=400, detail=f"请提供{label}签名")

    match = _DATA_URL_RE.match(data_url.strip())
    if not match:
        raise HTTPException(status_code=400, detail=f"{label}签名图片格式不正确，请重新签名")

    try:
        raw = base64.b64decode(match.group(2), validate=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"{label}签名图片数据无效") from exc

    if len(raw) < 100 or len(raw) > 3 * 1024 * 1024:
        raise HTTPException(status_code=400, detail=f"{label}签名图片大小异常（上限 3MB）")

    mime = match.group(1).lower()
    extension = "jpg" if "jpeg" in mime or "jpg" in mime else "png"
    filename = f"{number}_{kind}.{extension}"
    SIGNATURE_DIR.mkdir(parents=True, exist_ok=True)
    (SIGNATURE_DIR / filename).write_bytes(raw)
    return f"archives/signatures/{filename}"


def next_number(conn, table: str, number_field: str, prefix: str) -> str:
    """按当日已有编号的最大序号递增，避免删除记录后编号重复。"""
    rows = conn.execute(
        f"SELECT {number_field} FROM {table} WHERE {number_field} LIKE ?",
        (prefix + "%",),
    ).fetchall()
    max_seq = 0
    for row in rows:
        suffix = row[number_field][len(prefix):]
        if suffix.isdigit():
            max_seq = max(max_seq, int(suffix))
    return f"{prefix}{max_seq + 1:04d}"


def application_row_to_dict(row, mask_id: bool = False) -> dict:
    data = {key: row[key] for key in APPLICATION_FIELDS}
    data["id"] = row["id"]
    data["pdf_url"] = f"/api/applications/{row['id']}/pdf"
    for kind in SIGNATURE_KINDS:
        data[f"has_{kind}_signature"] = bool(row[f"{kind}_signature_path"])
        data[f"{kind}_signature_url"] = f"/api/applications/{row['id']}/signature/{kind}"
    if mask_id and data["id_card"] and len(data["id_card"]) > 8:
        data["id_card"] = (
            data["id_card"][:4]
            + "*" * (len(data["id_card"]) - 8)
            + data["id_card"][-4:]
        )
    return data


def event_row_to_dict(row) -> dict:
    data = {key: row[key] for key in EVENT_FIELDS}
    data["id"] = row["id"]
    data["pdf_url"] = f"/api/events/{row['id']}/pdf"
    for kind in SIGNATURE_KINDS:
        data[f"has_{kind}_signature"] = bool(row[f"{kind}_signature_path"])
        data[f"{kind}_signature_url"] = f"/api/events/{row['id']}/signature/{kind}"
    return data


def cleanup_files(paths) -> None:
    """尽力删除归档文件；文件不存在或删除失败都不影响主流程。"""
    for path in paths:
        if path.is_file():
            try:
                path.unlink()
            except OSError:
                pass
