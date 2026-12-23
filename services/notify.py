"""提交成功后的邮件通知服务。

- 使用标准库 smtplib，不引入额外依赖；发件参数由环境变量统一配置。
- 收件人来自数据库 notification_recipients 表中启用的邮箱，管理员页面可维护。
- 邮件发送在后台线程中执行，任何失败仅记录日志，绝不阻断工单/申请入库与 PDF 归档。
"""

import logging
import smtplib
import threading
from email.message import EmailMessage

from configs.config import (
    MAIL_FROM,
    MAIL_HOST,
    MAIL_PASSWORD,
    MAIL_PORT,
    MAIL_TIMEOUT,
    MAIL_USE_SSL,
    MAIL_USE_STARTTLS,
    MAIL_USER,
    mail_configured,
)
from core.db import get_conn

logger = logging.getLogger(__name__)


def get_active_recipients() -> list[dict]:
    """读取所有启用的通知收件邮箱。"""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, email, label, is_active, created_at "
            "FROM notification_recipients WHERE is_active = 1 ORDER BY id"
        ).fetchall()
    return [dict(row) for row in rows]


def build_submission_message(
    kind: str, number: str, created_at: str, detail: dict
) -> EmailMessage:
    """构造提交通知邮件：突出编号与创建时间，附带业务关键信息。"""
    title = "工号申请" if kind == "application" else "事件单"
    subject = f"【新{title}通知】{number} - {detail.get('name', '')}"

    lines = [
        f"有一份新的{title}已提交",
        "",
        f"业务类型：{title}",
        f"申请编号：{number}",
        f"创建时间：{created_at}",
        f"申请人：{detail.get('name', '')}",
        f"申请科室：{detail.get('department', '')}",
    ]
    if detail.get("apply_date"):
        lines.append(f"申请日期：{detail['apply_date']}")
    if detail.get("remark"):
        lines.append(f"备注说明：{detail['remark']}")
    lines.extend(["", "本邮件由系统自动发送，请登录系统查看完整记录。"])

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = MAIL_FROM
    msg.set_content("\n".join(lines), charset="utf-8")
    return msg


def _send_to(addresses: list[str], msg: EmailMessage) -> None:
    """真正执行 SMTP 发送；失败由调用方捕获。"""
    if not mail_configured():
        raise RuntimeError("邮件服务未配置（请设置 MAIL_HOST / MAIL_USER / MAIL_PASSWORD）")
    if not addresses:
        return

    message = EmailMessage()
    message["Subject"] = msg["Subject"]
    message["From"] = MAIL_FROM
    message["To"] = ", ".join(addresses)
    message.set_content(msg.get_content(), charset="utf-8")

    if MAIL_USE_SSL:
        with smtplib.SMTP_SSL(MAIL_HOST, MAIL_PORT, timeout=MAIL_TIMEOUT) as smtp:
            smtp.login(MAIL_USER, MAIL_PASSWORD)
            smtp.send_message(message, to_addrs=addresses)
    else:
        with smtplib.SMTP(MAIL_HOST, MAIL_PORT, timeout=MAIL_TIMEOUT) as smtp:
            if MAIL_USE_STARTTLS:
                smtp.starttls()
            smtp.login(MAIL_USER, MAIL_PASSWORD)
            smtp.send_message(message, to_addrs=addresses)


def send_test_mail(to: str) -> None:
    """同步发送测试邮件，供管理员在页面上校验 SMTP 配置，失败抛异常。"""
    msg = EmailMessage()
    msg["Subject"] = "【测试邮件】工号申请系统通知配置正常"
    msg["From"] = MAIL_FROM
    msg.set_content(
        "这是一封由工号申请系统发出的测试邮件。\n"
        "说明 SMTP 发件配置可用，提交工号申请或事件单时将自动推送编号与创建时间。",
        charset="utf-8",
    )
    _send_to([to], msg)


def _notify_async(kind: str, number: str, created_at: str, detail: dict) -> None:
    """后台线程任务：读收件人并发送通知，异常只记日志。"""
    try:
        if not mail_configured():
            logger.info("邮件通知未配置，跳过发送：%s %s", kind, number)
            return
        recipients = get_active_recipients()
        if not recipients:
            logger.info("没有启用的通知收件邮箱，跳过发送：%s %s", kind, number)
            return
        msg = build_submission_message(kind, number, created_at, detail)
        _send_to([r["email"] for r in recipients], msg)
        logger.info("提交通知已发送：%s %s -> %d 个收件人", kind, number, len(recipients))
    except Exception as exc:
        logger.exception("提交通知发送失败（不影响业务提交）：%s %s: %s", kind, number, exc)


def notify_submission(kind: str, number: str, created_at: str, detail: dict) -> None:
    """提交成功后触发异步邮件通知；本函数不会抛异常，也不会阻塞调用方。"""
    try:
        threading.Thread(
            target=_notify_async,
            args=(kind, number, created_at, detail),
            daemon=True,
            name=f"notify-{kind}",
        ).start()
    except Exception as exc:
        logger.exception("启动通知线程失败：%s", exc)
