"""鉴权模块：管理员登录令牌、下载令牌与 FastAPI 鉴权依赖。

账号密码存于 MySQL admin_accounts 表；令牌只作会话凭据，每次请求都查库实时校验。
"""

import base64
import hashlib
import hmac
import json
import secrets
import time

from fastapi import Header, HTTPException

from configs.config import (
    ADMIN_TOKEN_TTL,
    DOWNLOAD_TOKEN_TTL,
    ROLE_ADMIN,
    TOKEN_SECRET,
)
from core.db import get_conn, hash_password, verify_password

__all__ = [
    "ADMIN_TOKEN_TTL",
    "DOWNLOAD_TOKEN_TTL",
    "hash_password",
    "verify_password",
    "issue_admin_token",
    "issue_download_token",
    "check_record_access",
    "require_admin",
    "require_roles",
    "current_admin",
    "current_identity",
]


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign_payload(payload: dict) -> str:
    body = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(TOKEN_SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{signature}"


def _verify_signed_token(token: str, kind: str) -> dict | None:
    try:
        body, signature = token.rsplit(".", 1)
        expected = hmac.new(TOKEN_SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        payload = json.loads(_b64url_decode(body))
        if payload.get("kind") != kind or payload.get("exp", 0) < time.time():
            return None
        return payload
    except (ValueError, TypeError, KeyError):
        return None


def _password_fingerprint(password_hash: str) -> str:
    """密码指纹：改密码后旧令牌立即失效。"""
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]


def issue_admin_token(username: str, password_hash: str, role: str) -> str:
    return _sign_payload({
        "kind": "admin",
        "user": username,
        "role": role,
        "fp": _password_fingerprint(password_hash),
        "exp": time.time() + ADMIN_TOKEN_TTL,
        "nonce": secrets.token_hex(8),
    })


def _verify_admin_payload(payload: dict | None) -> dict | None:
    """查库实时校验：账号存在、启用、密码未变更。返回带最新角色的身份字典。"""
    if not payload:
        return None
    with get_conn() as conn:
        row = conn.execute(
            "SELECT password_hash, is_active, role FROM admin_accounts WHERE username = ?",
            (payload.get("user"),),
        ).fetchone()
    if row is None or not row["is_active"]:
        return None
    if not secrets.compare_digest(
        str(payload.get("fp", "")), _password_fingerprint(row["password_hash"])
    ):
        return None
    # 角色以库里的最新值为准，令牌里的 role 仅作辅助；改角色后旧令牌立即生效
    return {"username": payload["user"], "role": row["role"]}


def verify_admin_identity(payload: dict | None) -> bool:
    return _verify_admin_payload(payload) is not None


def issue_download_token(prefix: str, record_id: int) -> str:
    return _sign_payload({
        "kind": "download",
        "prefix": prefix,
        "id": record_id,
        "exp": time.time() + DOWNLOAD_TOKEN_TTL,
        "nonce": secrets.token_hex(8),
    })


def _check_download_token(token: str, prefix: str, record_id: int) -> bool:
    payload = _verify_signed_token(token or "", "download")
    return bool(
        payload
        and payload.get("prefix") == prefix
        and payload.get("id") == record_id
    )


def _identity_from_header(authorization: str | None) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="请先登录")
    payload = _verify_signed_token(authorization.split(None, 1)[1].strip(), "admin")
    identity = _verify_admin_payload(payload)
    if identity is None:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录")
    return identity


def _require_roles_from_header(authorization: str | None, roles: tuple[str, ...]) -> dict:
    """校验登录身份及角色；roles 为 None 时不校验角色（任意已登录用户）。"""
    identity = _identity_from_header(authorization)
    if roles is not None and identity["role"] not in roles:
        raise HTTPException(status_code=403, detail="当前账号无权访问该功能")
    return identity


def require_roles(*roles: str):
    """生成按角色鉴权的依赖工厂。不传参数表示任意已登录角色。"""
    allowed = roles or None

    def dependency(authorization: str | None = Header(default=None)) -> dict:
        return _require_roles_from_header(authorization, allowed)

    return dependency


def require_admin(authorization: str | None = Header(default=None)) -> None:
    """记录类接口鉴权：仅管理员。保留此依赖名，兼容已有路由。"""
    _require_roles_from_header(authorization, (ROLE_ADMIN,))


def current_identity(authorization: str | None = Header(default=None)) -> dict:
    """返回当前登录身份 {'username','role'}，完成实时校验。"""
    return _identity_from_header(authorization)


def current_admin(authorization: str | None = Header(default=None)) -> str:
    """兼容旧接口：返回当前账号名。"""
    return _identity_from_header(authorization)["username"]


def check_record_access(
    token: str, authorization: str | None, prefix: str, record_id: int
) -> None:
    """记录资源访问校验：一次性下载令牌 / URL 令牌 / 请求头令牌，后两者要求管理员角色。"""
    if _check_download_token(token, prefix, record_id):
        return
    if token:
        identity = _verify_admin_payload(_verify_signed_token(token, "admin"))
        if identity and identity["role"] == ROLE_ADMIN:
            return
    _require_roles_from_header(authorization, (ROLE_ADMIN,))
