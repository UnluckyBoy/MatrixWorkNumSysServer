"""管理员登录、身份校验与密码修改接口。"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

from core.db import get_conn, hash_password, verify_password
from core.schemas import AdminLogin, AdminPasswordChange
from core.security import ADMIN_TOKEN_TTL, current_admin, issue_admin_token, require_admin

router = APIRouter(prefix="/api/admin", tags=["管理员"])


@router.post("/login")
def admin_login(payload: AdminLogin):
    """管理员登录：查库校验账号密码，返回有时效的签名令牌。"""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT password_hash, is_active FROM admin_accounts WHERE username = ?",
            (payload.username,),
        ).fetchone()
    if row is None or not row["is_active"]:
        raise HTTPException(status_code=401, detail="管理员账号或密码错误")
    try:
        salt, expected = row["password_hash"].split("$", 1)
    except ValueError:
        raise HTTPException(status_code=500, detail="账号密码数据损坏，请联系维护人员")
    if not verify_password(payload.password, salt, expected):
        raise HTTPException(status_code=401, detail="管理员账号或密码错误")
    return {
        "token": issue_admin_token(payload.username, row["password_hash"]),
        "username": payload.username,
        "expires_in": ADMIN_TOKEN_TTL,
    }


@router.get("/verify")
def admin_verify(_: None = Depends(require_admin)):
    """查库实时校验当前身份是否有效，供前端进入记录页前调用。"""
    return {"valid": True}


@router.post("/change-password")
def admin_change_password(
    payload: AdminPasswordChange, username: str = Depends(current_admin)
):
    """修改当前管理员密码；成功后旧令牌立即失效。"""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT password_hash FROM admin_accounts WHERE username = ?",
            (username,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="管理员账号不存在")
    salt, expected = row["password_hash"].split("$", 1)
    if not verify_password(payload.old_password, salt, expected):
        raise HTTPException(status_code=400, detail="原密码不正确")
    new_salt, new_hash = hash_password(payload.new_password)
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        conn.execute(
            "UPDATE admin_accounts SET password_hash = ?, updated_at = ? WHERE username = ?",
            (f"{new_salt}${new_hash}", now, username),
        )
    return {"success": True, "message": "密码已修改，请重新登录"}
