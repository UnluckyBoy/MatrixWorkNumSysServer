"""数据库访问层：MySQL (PyMySQL)。

业务代码继续使用 ``with get_conn() as conn: conn.execute(sql, params)`` 的形式，
本模块内部把 sqlite 风格的 ``?`` / ``:name`` 占位符转换成 MySQL 的 ``%s``，
因此上层无需关心底层数据库类型。

连接参数可用环境变量覆盖：
    MYSQL_HOST / MYSQL_PORT / MYSQL_USER / MYSQL_PASSWORD / MYSQL_DATABASE

表结构与注释在 TABLE_SCHEMAS 中集中定义，服务启动时自动同步注释到数据库。
"""

import hashlib
import os
import re
import secrets
from contextlib import contextmanager
from datetime import datetime

import pymysql
import pymysql.cursors

from configs.config import BASE_DIR

DB_CONFIG = {
    "host": os.getenv("MYSQL_HOST", "192.168.0.124"),
    "port": int(os.getenv("MYSQL_PORT", "3306")),
    "user": os.getenv("MYSQL_USER", "matrix"),
    # 用 or 而非 getenv 默认值，避免 compose 传入空串时覆盖掉本机默认密码
    "password": os.getenv("MYSQL_PASSWORD") or "Shuaixiaohai.qf",
    "database": os.getenv("MYSQL_DATABASE", "matrixworknum"),
    "charset": "utf8mb4",
    "autocommit": False,
}

# 表结构：表名 -> (表注释, [(字段名, 列定义, 字段注释), ...])
TABLE_SCHEMAS = {
    "work_number_applications": (
        "工号申请记录表",
        [
            ("id", "INT AUTO_INCREMENT PRIMARY KEY", "主键ID"),
            ("app_no", "VARCHAR(64) NOT NULL UNIQUE", "工号申请编号，格式：GH+日期+4位序号"),
            ("name", "VARCHAR(128) NOT NULL", "申请人姓名"),
            ("gender", "VARCHAR(16)", "性别"),
            ("id_card", "VARCHAR(64)", "身份证号码"),
            ("department", "VARCHAR(128) NOT NULL", "申请科室"),
            ("position", "VARCHAR(128)", "岗位"),
            ("title", "VARCHAR(128)", "职称"),
            ("education", "VARCHAR(64)", "学历"),
            ("phone", "VARCHAR(32) NOT NULL", "联系电话，11位数字"),
            ("email", "VARCHAR(128)", "电子邮箱"),
            ("hire_date", "VARCHAR(32)", "入职日期，格式 YYYY-MM-DD"),
            ("license_no", "VARCHAR(64)", "执业证书编号"),
            ("sign_date", "VARCHAR(32)", "签署日期，格式 YYYY-MM-DD"),
            ("applicant_signature_path", "VARCHAR(512)", "申请人签名图片相对路径，位于 archives/signatures/"),
            ("dept_signature_path", "VARCHAR(512)", "科室负责人审核签名图片相对路径，位于 archives/signatures/"),
            ("medical_signature_path", "VARCHAR(512)", "医务科审核签名图片相对路径，位于 archives/signatures/"),
            ("leader_signature_path", "VARCHAR(512)", "院领导审核签名图片相对路径，位于 archives/signatures/"),
            ("current_level", "VARCHAR(32) NOT NULL DEFAULT 'dept'", "当前待审核层级：dept/medical/leader/done"),
            ("status", "VARCHAR(128) NOT NULL DEFAULT '待科室负责人审核'", "申请状态（审核流转文案）"),
            ("review_note", "VARCHAR(500) NOT NULL DEFAULT ''", "最近一次审核意见"),
            ("pdf_path", "VARCHAR(512)", "归档PDF相对路径，位于 archives/，终审通过后生成"),
            ("created_at", "VARCHAR(32) NOT NULL", "提交时间，ISO格式"),
            ("updated_at", "VARCHAR(32)", "最近一次审核时间，ISO格式"),
        ],
    ),
    "event_applications": (
        "事件单申请记录表",
        [
            ("id", "INT AUTO_INCREMENT PRIMARY KEY", "主键ID"),
            ("event_no", "VARCHAR(64) NOT NULL UNIQUE", "事件单编号，格式：SJ+日期+4位序号"),
            ("name", "VARCHAR(128) NOT NULL", "申请人姓名"),
            ("phone", "VARCHAR(32) NOT NULL", "联系电话，11位数字"),
            ("department", "VARCHAR(128) NOT NULL", "申请科室"),
            ("apply_date", "VARCHAR(32) NOT NULL", "申请日期，格式 YYYY-MM-DD"),
            ("remark", "TEXT NOT NULL", "备注说明，必填"),
            ("applicant_signature_path", "VARCHAR(512)", "申请人签名图片相对路径，位于 archives/signatures/"),
            ("dept_signature_path", "VARCHAR(512)", "科室负责人审核签名图片相对路径，位于 archives/signatures/"),
            ("medical_signature_path", "VARCHAR(512)", "医务科审核签名图片相对路径，位于 archives/signatures/"),
            ("leader_signature_path", "VARCHAR(512)", "院领导审核签名图片相对路径，位于 archives/signatures/"),
            ("current_level", "VARCHAR(32) NOT NULL DEFAULT 'dept'", "当前待审核层级：dept/medical/leader/done"),
            ("status", "VARCHAR(128) NOT NULL DEFAULT '待科室负责人审核'", "申请状态（审核流转文案）"),
            ("review_note", "VARCHAR(500) NOT NULL DEFAULT ''", "最近一次审核意见"),
            ("pdf_path", "VARCHAR(512)", "归档PDF相对路径，位于 archives/，终审通过后生成"),
            ("created_at", "VARCHAR(32) NOT NULL", "提交时间，ISO格式"),
            ("updated_at", "VARCHAR(32)", "最近一次审核时间，ISO格式"),
        ],
    ),
    "approval_logs": (
        "审核留痕表",
        [
            ("id", "INT AUTO_INCREMENT PRIMARY KEY", "主键ID"),
            ("record_type", "VARCHAR(16) NOT NULL", "记录类型：application工号申请 / event事件单"),
            ("record_id", "INT NOT NULL", "关联记录ID"),
            ("level", "VARCHAR(32) NOT NULL", "审核层级：dept科室负责人/medical医务科/leader院领导"),
            ("action", "VARCHAR(16) NOT NULL", "审核动作：approve通过 / return退回"),
            ("note", "VARCHAR(500) NOT NULL DEFAULT ''", "审核意见"),
            ("signature_path", "VARCHAR(512)", "该级审核签名图片相对路径"),
            ("created_at", "VARCHAR(32) NOT NULL", "审核时间，ISO格式"),
        ],
    ),
    "admin_accounts": (
        "管理员账号表",
        [
            ("id", "INT AUTO_INCREMENT PRIMARY KEY", "主键ID"),
            ("username", "VARCHAR(64) NOT NULL UNIQUE", "管理员账号"),
            ("password_hash", "VARCHAR(128) NOT NULL", "密码哈希（PBKDF2-SHA256，不存明文）"),
            ("is_active", "TINYINT(1) NOT NULL DEFAULT 1", "是否启用：1启用 0禁用"),
            ("created_at", "VARCHAR(32) NOT NULL", "创建时间，ISO格式"),
            ("updated_at", "VARCHAR(32) NOT NULL", "更新时间，ISO格式"),
        ],
    ),
}


def _build_create_sql() -> str:
    """按 TABLE_SCHEMAS 生成带中文注释的建表语句。"""
    statements = []
    for table, (table_comment, columns) in TABLE_SCHEMAS.items():
        column_sql = ",\n    ".join(
            f"{name} {definition} COMMENT '{comment}'"
            for name, definition, comment in columns
        )
        statements.append(
            f"CREATE TABLE IF NOT EXISTS {table} (\n    {column_sql}\n) "
            f"ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci "
            f"COMMENT='{table_comment}'"
        )
    return ";\n\n".join(statements) + ";"


CREATE_TABLE_SQL = _build_create_sql()

INDEXES = [
    ("idx_applications_app_no", "work_number_applications", "app_no"),
    ("idx_applications_created_at", "work_number_applications", "created_at"),
    ("idx_applications_department", "work_number_applications", "department"),
    ("idx_applications_current_level", "work_number_applications", "current_level"),
    ("idx_events_event_no", "event_applications", "event_no"),
    ("idx_events_created_at", "event_applications", "created_at"),
    ("idx_events_department", "event_applications", "department"),
    ("idx_events_current_level", "event_applications", "current_level"),
    ("idx_approval_logs_record", "approval_logs", "record_type, record_id"),
]

# 旧库升级：保留历史记录，仅补齐新列（两张业务表都要迁移）
BUSINESS_TABLES = ("work_number_applications", "event_applications")
MIGRATION_COLUMNS = {
    "work_number_applications": [
        ("sign_date", "VARCHAR(32)"),
        ("applicant_signature_path", "VARCHAR(512)"),
        ("dept_signature_path", "VARCHAR(512)"),
        ("medical_signature_path", "VARCHAR(512)"),
        ("leader_signature_path", "VARCHAR(512)"),
        ("current_level", "VARCHAR(32) NOT NULL DEFAULT 'dept'"),
        ("review_note", "VARCHAR(500) NOT NULL DEFAULT ''"),
        ("updated_at", "VARCHAR(32)"),
    ],
    "event_applications": [
        ("applicant_signature_path", "VARCHAR(512)"),
        ("dept_signature_path", "VARCHAR(512)"),
        ("medical_signature_path", "VARCHAR(512)"),
        ("leader_signature_path", "VARCHAR(512)"),
        ("current_level", "VARCHAR(32) NOT NULL DEFAULT 'dept'"),
        ("review_note", "VARCHAR(500) NOT NULL DEFAULT ''"),
        ("updated_at", "VARCHAR(32)"),
    ],
}

_NAMED_PARAM_RE = re.compile(r":([a-zA-Z_]\w*)")


def _adapt_sql(sql: str, params):
    """把 sqlite 风格占位符转换为 PyMySQL 可接受的 ``%s``。"""
    if isinstance(params, dict):
        names = []

        def replace(match):
            names.append(match.group(1))
            return "%s"

        adapted = _NAMED_PARAM_RE.sub(replace, sql)
        try:
            ordered = tuple(params[name] for name in names)
        except KeyError as exc:
            raise ValueError(f"SQL 命名参数缺失: {exc}") from exc
        return adapted, ordered
    if params is not None and "?" in sql:
        return sql.replace("?", "%s"), params
    return sql, params


class MySQLConnection:
    """薄封装：提供 sqlite3 风格的 execute/fetch 接口。"""

    def __init__(self, conn):
        self._conn = conn
        self._cursor = conn.cursor(pymysql.cursors.DictCursor)

    def execute(self, sql: str, params=None):
        adapted, values = _adapt_sql(sql, params)
        self._cursor.execute(adapted, values)
        return self

    def executemany(self, sql: str, seq_params):
        adapted, _ = _adapt_sql(sql, ())
        self._cursor.executemany(adapted, seq_params)
        return self

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    @property
    def lastrowid(self):
        return self._cursor.lastrowid

    @property
    def rowcount(self):
        return self._cursor.rowcount

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._cursor.close()
        self._conn.close()


@contextmanager
def get_conn():
    raw = pymysql.connect(**DB_CONFIG, connect_timeout=10)
    conn = MySQLConnection(raw)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _column_names(conn, table: str) -> set:
    rows = conn.execute(
        """
        SELECT COLUMN_NAME FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s
        """,
        (table,),
    ).fetchall()
    return {row["COLUMN_NAME"] for row in rows}


def _create_indexes(conn):
    # 表名从 INDEXES 动态提取，避免新增表/索引时漏掉导致重复创建（MySQL 报 1061）
    index_tables = sorted({table for _, table, _ in INDEXES})
    placeholders = ", ".join(["%s"] * len(index_tables))
    existing = {
        row["INDEX_NAME"]
        for row in conn.execute(
            f"""
            SELECT DISTINCT INDEX_NAME FROM information_schema.STATISTICS
            WHERE TABLE_SCHEMA = DATABASE()
              AND TABLE_NAME IN ({placeholders})
            """,
            tuple(index_tables),
        ).fetchall()
    }
    for name, table, column in INDEXES:
        if name not in existing:
            conn.execute(f"CREATE INDEX {name} ON {table} ({column})")


def _sync_comments(conn):
    """把 TABLE_SCHEMAS 中定义的注释同步到已有表，仅修改不一致的项。"""
    table_rows = conn.execute(
        """
        SELECT TABLE_NAME, TABLE_COMMENT FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = DATABASE()
        """
    ).fetchall()
    table_comments = {row["TABLE_NAME"]: row["TABLE_COMMENT"] for row in table_rows}

    column_rows = conn.execute(
        """
        SELECT TABLE_NAME, COLUMN_NAME, COLUMN_COMMENT FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
        """
    ).fetchall()
    column_comments = {
        (row["TABLE_NAME"], row["COLUMN_NAME"]): row["COLUMN_COMMENT"]
        for row in column_rows
    }

    for table, (table_comment, columns) in TABLE_SCHEMAS.items():
        if table_comments.get(table) != table_comment:
            conn.execute(f"ALTER TABLE {table} COMMENT = '{table_comment}'")
        for name, definition, comment in columns:
            if column_comments.get((table, name)) != comment:
                # 已有主键/唯一约束时不能在 MODIFY 中重复声明，否则报 1068/1061
                modify_definition = definition.replace(" PRIMARY KEY", "").replace(" UNIQUE", "")
                conn.execute(
                    f"ALTER TABLE {table} MODIFY COLUMN {name} "
                    f"{modify_definition} COMMENT '{comment}'"
                )


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """PBKDF2-SHA256 加盐哈希，返回 (salt, hash)。"""
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), 120_000
    ).hex()
    return salt, digest


def verify_password(password: str, salt: str, expected_hash: str) -> bool:
    """校验密码，使用常量时间比较。"""
    try:
        _, digest = hash_password(password, salt)
        return secrets.compare_digest(digest, expected_hash)
    except (ValueError, TypeError):
        return False


def init_db():
    with get_conn() as conn:
        for statement in CREATE_TABLE_SQL.split(";"):
            if statement.strip():
                conn.execute(statement)

        for table in BUSINESS_TABLES:
            existing = _column_names(conn, table)
            for column, column_type in MIGRATION_COLUMNS[table]:
                if column not in existing:
                    conn.execute(
                        f"ALTER TABLE {table} ADD COLUMN {column} {column_type}"
                    )
            # 历史记录（本次改造前已归档）统一标记为终态，避免卡在待审核
            if "current_level" in existing:
                conn.execute(
                    f"UPDATE {table} SET current_level = 'done', status = '已完成' "
                    "WHERE current_level = 'dept' AND status = '已提交'"
                )
            else:
                # 本次刚刚加上 current_level，全部是历史记录
                conn.execute(
                    f"UPDATE {table} SET current_level = 'done', status = '已完成' "
                    "WHERE status = '已提交'"
                )

        _create_indexes(conn)

        # 首次启动时写入默认管理员账号（仅当表中无任何账号时）
        count = conn.execute("SELECT COUNT(*) AS n FROM admin_accounts").fetchone()["n"]
        if count == 0:
            salt, digest = hash_password("matrix@9527")
            now = datetime.now().isoformat(timespec="seconds")
            conn.execute(
                "INSERT INTO admin_accounts (username, password_hash, is_active, created_at, updated_at) "
                "VALUES (?, ?, 1, ?, ?)",
                ("matrix", f"{salt}${digest}", now, now),
            )

        _sync_comments(conn)
