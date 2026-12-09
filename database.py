"""兼容导入层：数据库访问实现已迁移到 app/db.py。"""

from core.db import (
    BASE_DIR,
    DB_CONFIG,
    INDEXES,
    MIGRATION_COLUMNS,
    MySQLConnection,
    TABLE_SCHEMAS,
    CREATE_TABLE_SQL,
    get_conn,
    hash_password,
    init_db,
    verify_password,
)

__all__ = [
    "BASE_DIR",
    "DB_CONFIG",
    "INDEXES",
    "MIGRATION_COLUMNS",
    "MySQLConnection",
    "TABLE_SCHEMAS",
    "CREATE_TABLE_SQL",
    "get_conn",
    "hash_password",
    "init_db",
    "verify_password",
]
