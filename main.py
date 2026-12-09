"""医疗机构工号申请系统 - 后端服务入口。

保持单文件入口易读：这里只做应用装配、健康检查和本地启动。
页面由独立的前端容器提供，本服务只提供 API。
业务实现放在顶层包 configs / core / routers / services 中。
"""

import os
from contextlib import asynccontextmanager
from datetime import datetime

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from configs.config import ARCHIVES_DIR, SIGNATURE_DIR
from core.db import init_db
from routers import admin, applications, events, review


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    ARCHIVES_DIR.mkdir(parents=True, exist_ok=True)
    SIGNATURE_DIR.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title="医疗机构工号申请系统", version="1.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok", "time": datetime.now().isoformat(timespec="seconds")}


app.include_router(admin.router)
app.include_router(applications.router)
app.include_router(events.router)
app.include_router(review.router)


if __name__ == "__main__":
    # 支持在 PyCharm 中直接右键 main.py -> Run，也可用环境变量覆盖端口
    uvicorn.run(
        "main:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "9528")),
        reload=False,
    )
