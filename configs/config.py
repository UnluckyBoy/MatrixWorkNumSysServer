"""全局路径与常量配置。"""

import os
from pathlib import Path

# 后端根目录（MatrixWorkNumSysServer）
BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env_file(path: Path) -> None:
    """轻量加载 .env：仅填充尚未设置的环境变量，不覆盖已有值，也不输出任何内容。"""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key or key in os.environ:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ[key] = value


# 兼容本地直接运行（如 PyCharm）与 Docker Compose 部署：
# Compose 已注入的环境变量优先，这里只补充缺失项。
for _env_path in (BASE_DIR / ".env", BASE_DIR / "deploy" / ".env"):
    _load_env_file(_env_path)

ARCHIVES_DIR = BASE_DIR / "archives"
SIGNATURE_DIR = ARCHIVES_DIR / "signatures"

FONTS_DIR = BASE_DIR / "configs" / "fonts"
PREFERRED_FONT_PATH = FONTS_DIR / "HarmonyOS_Sans_SC_Medium.ttf"

SIGNATURE_KINDS = {"applicant": "申请人", "dept": "科室负责人"}

# 角色定义
ROLE_ADMIN = "admin"              # 管理员：全部菜单 + 账号管理
ROLE_SPECIALIST = "specialist"   # 科室专员：工号申请 + 事件单
ROLE_USER = "user"               # 普通用户：仅工号申请
ROLES = (ROLE_ADMIN, ROLE_SPECIALIST, ROLE_USER)
ROLE_LABELS = {
    ROLE_ADMIN: "管理员",
    ROLE_SPECIALIST: "科室专员",
    ROLE_USER: "普通用户",
}

# 管理员鉴权
TOKEN_SECRET = "matrix-worknumsys-local-secret"
ADMIN_TOKEN_TTL = 8 * 3600  # 管理员令牌 8 小时
DOWNLOAD_TOKEN_TTL = 30 * 60  # 提交后直接下载 PDF 的令牌 30 分钟

# 邮件通知（通用 SMTP，通过环境变量配置；未配置 HOST/USER/PASSWORD 时静默跳过）
MAIL_HOST = os.getenv("MAIL_HOST", "").strip()
MAIL_PORT = int(os.getenv("MAIL_PORT", "465"))
MAIL_USER = os.getenv("MAIL_USER", "").strip()
MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
MAIL_USE_SSL = os.getenv("MAIL_USE_SSL", "true").strip().lower() in ("1", "true", "yes")
MAIL_USE_STARTTLS = os.getenv("MAIL_USE_STARTTLS", "false").strip().lower() in (
    "1", "true", "yes"
)
MAIL_FROM = os.getenv("MAIL_FROM", "").strip() or MAIL_USER
MAIL_TIMEOUT = 10  # 秒，避免网络异常拖慢提交接口


def mail_configured() -> bool:
    """是否具备完整发信配置。"""
    return bool(MAIL_HOST and MAIL_USER and MAIL_PASSWORD and MAIL_FROM)
