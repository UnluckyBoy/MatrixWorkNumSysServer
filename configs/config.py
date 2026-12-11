"""全局路径与常量配置。"""

from pathlib import Path

# 后端根目录（MatrixWorkNumSysServer）
BASE_DIR = Path(__file__).resolve().parent.parent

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
