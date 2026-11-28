from __future__ import annotations

from .auth import SUPABASE, backend, current_user, in_guest_mode

SIGN_IN, PRODUCT, ACADEMIC, SETUP, GUEST = "sign_in", "product", "academic", "setup", "guest"
ABOUT_PAGE = ("product/about.py", "About & privacy", "🔒", False)

PRODUCT_PAGES = [
    ("product/chat.py", "Chat", "💬", True),
    ("product/memory.py", "My memory", "🧠", False),
    ("product/progress.py", "Progress", "📈", False),
    ("product/settings.py", "Settings", "⚙️", False),
    ABOUT_PAGE,
]
GUEST_PAGES = [
    ("product/guest_chat.py", "Chat", "💬", True),
    ABOUT_PAGE,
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
    from .health import missing_required

    if backend() != SUPABASE:
        return ACADEMIC
    if current_user():
        return PRODUCT
    if in_guest_mode():
        return GUEST
    return SETUP if missing_required() else SIGN_IN


def page_specs(mode: str) -> list[tuple[str, str, str, bool]]:
    if mode == PRODUCT:
        return PRODUCT_PAGES
    if mode == GUEST:
        return GUEST_PAGES
    if mode == ACADEMIC:
        return ACADEMIC_PAGES
    return []
