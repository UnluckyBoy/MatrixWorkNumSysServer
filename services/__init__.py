"""业务服务包：与 HTTP 无关的能力。"""

from .pdf import generate_event_pdf, generate_pdf

__all__ = ["generate_pdf", "generate_event_pdf"]
