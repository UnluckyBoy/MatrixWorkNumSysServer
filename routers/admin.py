"""管理员登录、身份校验与密码修改接口。"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

from configs.config import ROLE_ADMIN, ROLE_LABELS
from core.db import get_conn, hash_password, verify_password
from core.schemas import (
    AdminLogin,
    AdminPasswordChange,
    UserCreate,
    UserPasswordReset,
    UserUpdate,
)
from core.security import (
    ADMIN_TOKEN_TTL,
    current_admin,
    current_identity,
    issue_admin_token,
    require_admin,
)

# 账号管理接口统一要求管理员角色
require_admin_role = require_admin

router = APIRouter(prefix="/api/admin", tags=["管理员"])


@router.post("/login")
def admin_login(payload: AdminLogin):
    """登录：查库校验账号密码，返回带角色的时效签名令牌。"""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT password_hash, is_active, role FROM admin_accounts WHERE username = ?",
            (payload.username,),
        ).fetchone()
    if row is None or not row["is_active"]:
        raise HTTPException(status_code=401, detail="账号或密码错误，或账号已被禁用")
    try:
        salt, expected = row["password_hash"].split("$", 1)
    except ValueError:
        raise HTTPException(status_code=500, detail="账号密码数据损坏，请联系维护人员")
    if not verify_password(payload.password, salt, expected):
        raise HTTPException(status_code=401, detail="账号或密码错误")
    return {
        "token": issue_admin_token(payload.username, row["password_hash"], row["role"]),
        "username": payload.username,
        "role": row["role"],
        "role_label": ROLE_LABELS.get(row["role"], row["role"]),
        "expires_in": ADMIN_TOKEN_TTL,
    }


@router.get("/verify")
def admin_verify(identity: dict = Depends(current_identity)):
    """查库实时校验当前身份，返回最新角色，供前端路由守卫使用。"""
    return {
        "valid": True,
        "username": identity["username"],
        "role": identity["role"],
        "role_label": ROLE_LABELS.get(identity["role"], identity["role"]),
    }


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


# ---------------------------------------------------------------- 账号管理


def _admin_count(conn) -> int:
    return conn.execute(
        "SELECT COUNT(*) AS n FROM admin_accounts WHERE role = ? AND is_active = 1",
        (ROLE_ADMIN,),
    ).fetchone()["n"]


@router.get("/users")
def list_users(_: None = Depends(require_admin_role)):
    """账号列表，仅管理员可访问。"""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, username, role, is_active, created_at, updated_at "
            "FROM admin_accounts ORDER BY id"
        ).fetchall()
    return [
        {
            "id": row["id"],
            "username": row["username"],
            "role": row["role"],
            "role_label": ROLE_LABELS.get(row["role"], row["role"]),
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]


@router.post("/users", status_code=201)
def create_user(payload: UserCreate, actor: dict = Depends(current_identity)):
    """创建账号，仅管理员可访问。"""
    if actor["role"] != ROLE_ADMIN:
        raise HTTPException(status_code=403, detail="仅管理员可创建账号")
    with get_conn() as conn:
        exists = conn.execute(
            "SELECT COUNT(*) AS n FROM admin_accounts WHERE username = ?",
            (payload.username,),
        ).fetchone()["n"]
        if exists:
            raise HTTPException(status_code=400, detail="账号已存在")
        salt, digest = hash_password(payload.password)
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            "INSERT INTO admin_accounts (username, password_hash, role, is_active, created_at, updated_at) "
            "VALUES (?, ?, ?, 1, ?, ?)",
            (payload.username, f"{salt}${digest}", payload.role, now, now),
        )
    return {"success": True, "username": payload.username, "role": payload.role}


@router.put("/users/{user_id}")
def update_user(
    user_id: int, payload: UserUpdate, actor: dict = Depends(current_identity)
):
    """修改角色或启用状态，仅管理员可访问；不允许停掉最后一个启用状态的管理员。"""
    if actor["role"] != ROLE_ADMIN:
        raise HTTPException(status_code=403, detail="仅管理员可修改账号")
    with get_conn() as conn:
        target = conn.execute(
            "SELECT username, role, is_active FROM admin_accounts WHERE id = ?", (user_id,)
        ).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="账号不存在")

        new_role = payload.role if payload.role is not None else target["role"]
        new_active = (
            payload.is_active if payload.is_active is not None else bool(target["is_active"])
        )

        # 防止把最后一个启用的管理员降级或禁用，导致无人可管理
        was_active_admin = target["role"] == ROLE_ADMIN and bool(target["is_active"])
        will_be_admin = new_role == ROLE_ADMIN and new_active
        if was_active_admin and not will_be_admin and _admin_count(conn) <= 1:
            raise HTTPException(status_code=400, detail="必须保留至少一个启用的管理员账号")

        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            "UPDATE admin_accounts SET role = ?, is_active = ?, updated_at = ? WHERE id = ?",
            (new_role, 1 if new_active else 0, now, user_id),
        )
    return {"success": True}


@router.post("/users/{user_id}/reset-password")
def reset_user_password(
    user_id: int, payload: UserPasswordReset, actor: dict = Depends(current_identity)
):
    """重置指定账号密码，仅管理员可访问；目标账号旧令牌立即失效。"""
    if actor["role"] != ROLE_ADMIN:
        raise HTTPException(status_code=403, detail="仅管理员可重置密码")
    with get_conn() as conn:
        target = conn.execute(
            "SELECT username FROM admin_accounts WHERE id = ?", (user_id,)
        ).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="账号不存在")
        salt, digest = hash_password(payload.new_password)
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            "UPDATE admin_accounts SET password_hash = ?, updated_at = ? WHERE id = ?",
            (f"{salt}${digest}", now, user_id),
        )
    return {"success": True, "message": "密码已重置"}


@router.delete("/users/{user_id}")
def delete_user(user_id: int, actor: dict = Depends(current_identity)):
    """删除账号，仅管理员可访问；不允许删除自己或最后一个管理员。"""
    if actor["role"] != ROLE_ADMIN:
        raise HTTPException(status_code=403, detail="仅管理员可删除账号")
    with get_conn() as conn:
        target = conn.execute(
            "SELECT username, role, is_active FROM admin_accounts WHERE id = ?", (user_id,)
        ).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="账号不存在")
        if target["username"] == actor["username"]:
            raise HTTPException(status_code=400, detail="不能删除当前登录的账号")
        if (
            target["role"] == ROLE_ADMIN
            and bool(target["is_active"])
            and _admin_count(conn) <= 1
        ):
            raise HTTPException(status_code=400, detail="必须保留至少一个启用的管理员账号")
        conn.execute("DELETE FROM admin_accounts WHERE id = ?", (user_id,))
    return {"success": True}
