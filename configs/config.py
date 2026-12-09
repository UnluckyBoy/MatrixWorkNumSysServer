"""全局路径与常量配置。"""

import os
from pathlib import Path

# 后端根目录（MatrixWorkNumSysServer）
BASE_DIR = Path(__file__).resolve().parent.parent

ARCHIVES_DIR = BASE_DIR / "archives"
SIGNATURE_DIR = ARCHIVES_DIR / "signatures"

FONTS_DIR = BASE_DIR / "configs" / "fonts"
PREFERRED_FONT_PATH = FONTS_DIR / "HarmonyOS_Sans_SC_Medium.ttf"

# 签名层级：申请人签名在提交时产生，其余三级在审核环节依次产生
SIGNATURE_KINDS = {
    "applicant": "申请人",
    "dept": "科室负责人",
    "medical": "医务科",
    "leader": "院领导",
}

# 审核层级与流转顺序（与 SIGNATURE_KINDS 的审核部分一致）
REVIEW_LEVELS = {
    "dept": "科室负责人",
    "medical": "医务科",
    "leader": "院领导",
}
REVIEW_LEVEL_ORDER = ["dept", "medical", "leader"]

# 状态文案
STATUS_PENDING_TEMPLATE = "待{level_name}审核"
STATUS_COMPLETED = "已完成"
STATUS_RETURNED_TEMPLATE = "已退回至{level_name}"
LEVEL_DONE = "done"

# 管理员鉴权
TOKEN_SECRET = "matrix-worknumsys-local-secret"
ADMIN_TOKEN_TTL = 8 * 3600  # 管理员令牌 8 小时
DOWNLOAD_TOKEN_TTL = 30 * 60  # 提交后直接下载 PDF 的令牌 30 分钟
REVIEW_TOKEN_TTL = 365 * 24 * 3600  # 审核专属链接长期有效，避免反复分发

# 审核链接的前端页面地址（生成链接时使用；部署后按实际域名/端口调整）
REVIEW_BASE_URL = os.getenv("REVIEW_BASE_URL", "http://localhost:9529")
