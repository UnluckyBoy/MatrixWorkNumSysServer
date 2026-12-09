"""兼容导入层：PDF 生成实现已迁移到 app/services/pdf.py。"""

from services.pdf import generate_event_pdf, generate_pdf

__all__ = ["generate_pdf", "generate_event_pdf"]
