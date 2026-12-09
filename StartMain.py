"""本地启动入口：支持 PyCharm 直接运行 python StartMain.py。"""

import os

import uvicorn

from main import app  # noqa: F401  导入即完成应用装配，便于 IDE 识别

if __name__ == "__main__":
    # 支持在 PyCharm 中直接右键 StartMain.py -> Run，也可用环境变量覆盖端口
    uvicorn.run(
        "main:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "9528")),
        reload=False,
    )
