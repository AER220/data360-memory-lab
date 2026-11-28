from __future__ import annotations

from .auth import current_user, needs_sign_in

SIGN_IN, PRODUCT, ACADEMIC = "sign_in", "product", "academic"

PRODUCT_PAGES = [
    ("product/chat.py", "Chat", "💬", True),
    ("product/memory.py", "My memory", "🧠", False),
    ("product/progress.py", "Progress", "📈", False),
    ("product/settings.py", "Settings", "⚙️", False),
]
ACADEMIC_PAGES = [
    ("pages/0_Overview.py", "Overview", "🧠", True),
    ("pages/1_Data_Explorer.py", "Data Explorer", "🔎", False),
    ("pages/2_Chat_and_Memory.py", "Chat and Memory", "💬", False),
    ("pages/3_Memory_Timeline.py", "Memory Timeline", "🕒", False),
    ("pages/4_Evaluation.py", "Evaluation", "📊", False),
    ("pages/5_Lab.py", "Lab 9: Memory Lab", "🧪", False),
]


def nav_mode() -> str:
    if needs_sign_in():
        return SIGN_IN
    return PRODUCT if current_user() else ACADEMIC


def page_specs(mode: str) -> list[tuple[str, str, str, bool]]:
    if mode == PRODUCT:
        return PRODUCT_PAGES
    if mode == ACADEMIC:
        return ACADEMIC_PAGES
    return []
