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
    REVIEW_LEVEL_ORDER,
    REVIEW_TOKEN_TTL,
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
    "issue_review_token",
    "verify_review_token",
    "require_review_level",
    "check_record_access",
    "require_admin",
    "current_admin",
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


def issue_admin_token(username: str, password_hash: str) -> str:
    return _sign_payload({
        "kind": "admin",
        "user": username,
        "fp": _password_fingerprint(password_hash),
        "exp": time.time() + ADMIN_TOKEN_TTL,
        "nonce": secrets.token_hex(8),
    })


def verify_admin_identity(payload: dict | None) -> bool:
    """查库实时校验：账号存在、启用、密码未变更。"""
    if not payload:
        return False
    with get_conn() as conn:
        row = conn.execute(
            "SELECT password_hash, is_active FROM admin_accounts WHERE username = ?",
            (payload.get("user"),),
        ).fetchone()
    if row is None or not row["is_active"]:
        return False
    return secrets.compare_digest(
        str(payload.get("fp", "")), _password_fingerprint(row["password_hash"])
    )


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


def issue_review_token(level: str) -> str:
    """签发某一审核层级的专属链接令牌（长期有效，绑定层级）。"""
    if level not in REVIEW_LEVEL_ORDER:
        raise ValueError(f"未知审核层级：{level}")
    return _sign_payload({
        "kind": "review",
        "level": level,
        "exp": time.time() + REVIEW_TOKEN_TTL,
        "nonce": secrets.token_hex(8),
    })


def verify_review_token(token: str) -> dict | None:
    """校验审核令牌，返回 payload；无效、伪造或层级不合法均返回 None。"""
    payload = _verify_signed_token(token or "", "review")
    if not payload or payload.get("level") not in REVIEW_LEVEL_ORDER:
        return None
    return payload


def require_review_level(token: str, expected_level: str) -> str:
    """校验令牌有效且层级匹配，否则抛出 401/403。"""
    payload = verify_review_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="审核链接无效或已过期")
    if payload["level"] != expected_level:
        raise HTTPException(status_code=403, detail="该链接无权审核此层级，请使用对应层级的专属链接")
    return payload["level"]


def _require_admin_from_header(authorization: str | None) -> None:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="请先登录管理员账号")
    payload = _verify_signed_token(authorization.split(None, 1)[1].strip(), "admin")
    if not verify_admin_identity(payload):
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录")


def check_record_access(
    token: str, authorization: str | None, prefix: str, record_id: int
) -> None:
    """记录资源访问校验：一次性下载令牌 / URL 中的管理员令牌 / 请求头令牌，三者任一有效即可。"""
    if _check_download_token(token, prefix, record_id):
        return
    if token and verify_admin_identity(_verify_signed_token(token, "admin")):
        return
    _require_admin_from_header(authorization)


def require_admin(authorization: str | None = Header(default=None)) -> None:
    """记录类接口的鉴权依赖。"""
    _require_admin_from_header(authorization)


def current_admin(authorization: str | None = Header(default=None)) -> str:
    """返回当前令牌对应的管理员账号，同时完成实时校验。"""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="请先登录管理员账号")
    payload = _verify_signed_token(authorization.split(None, 1)[1].strip(), "admin")
    if not verify_admin_identity(payload):
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录")
    return payload["user"]
