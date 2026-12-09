"""兼容导入层：请求数据模型已迁移到 app/schemas.py。"""

from core.schemas import (
    AdminLogin,
    AdminPasswordChange,
    ApplicationCreate,
    ApplicationOut,
    EventCreate,
)

__all__ = [
    "AdminLogin",
    "AdminPasswordChange",
    "ApplicationCreate",
    "ApplicationOut",
    "EventCreate",
]
