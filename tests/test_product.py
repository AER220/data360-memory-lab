"""Small product helpers: page lists, chat groups, source chips and the logo.

Signed-in users get only the product pages. Chips escape their text and only link to http addresses.
"""
from datetime import datetime, timezone

from data360.navigation import ACADEMIC, PRODUCT, page_specs
from data360.product_ui import _chips, group_chats, source_list


def test_signed_in_users_get_only_product_pages():
    product = [title for _, title, _, _ in page_specs(PRODUCT)]
    assert product == ["Chat", "My memory", "Progress", "Settings", "About & privacy"]
    assert [p for p, _, _, default in page_specs(PRODUCT) if default] == ["product/chat.py"]
    academic = [title for _, title, _, _ in page_specs(ACADEMIC)]
    assert {"Overview", "Data Explorer", "Memory Timeline", "Evaluation", "Lab 9: Memory Lab"} <= set(academic)
    assert not set(product) & set(academic)


def test_group_chats_today_week_older():
    now = datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc)
    chats = [{"id": "a", "updated_at": "2026-11-28T09:00:00+00:00"},
             {"id": "b", "updated_at": "2026-11-25T09:00:00+00:00"},
             {"id": "c", "updated_at": "2026-10-01T09:00:00+00:00"},
             {"id": "d", "updated_at": "2026-11-21T09:00:00+00:00"}]
    groups = [(label, [c["id"] for c in items]) for label, items in group_chats(chats, now)]
    assert groups == [("Today", ["a"]), ("Earlier", ["b", "c", "d"])]
    chats.append({"id": "y", "updated_at": "2026-11-27T22:00:00+00:00"})
    assert [label for label, _ in group_chats(chats, now)] == ["Today", "Yesterday", "Earlier"]
    assert group_chats([], now) == []


def test_sources_split_cited_and_checked():
    refs = [{"chunk_id": "N028", "title": "filter", "source_url": "https://dplyr.tidyverse.org/reference/filter.html", "kind": "note"},
            {"chunk_id": "N030", "title": "select", "source_url": "https://dplyr.tidyverse.org/reference/select.html", "kind": "note"}]
    out = source_list("Use filter() [N028].", refs)
    assert [(s["id"], s["cited"]) for s in out] == [("N028", True), ("N030", False)]


def test_chips_escape_text_and_only_link_http():
    html = _chips([{"id": "N1", "title": "<script>x</script>", "url": "javascript:alert(1)"},
                   {"id": "N2", "title": "ok", "url": "https://example.org/?a=1&b=\"2\""}])
    assert "<script>" not in html and "javascript:" not in html
    assert 'href="https://example.org/?a=1&amp;b=&quot;2&quot;"' in html


def test_r_symbols_find_the_assignment_note():
    from data360 import knowledge

    assert [r["chunk_id"] for r in knowledge.search_notes("What is the difference between <- and =?")][:1] == ["N004"]
    assert [r["chunk_id"] for r in knowledge.search_notes("what does %>% do")][:1] == ["N035"]
    assert knowledge.search_notes("tell me about AI and R connection") == []
    assert knowledge.expand_query("x == 1") == "x == 1 comparison logical equal"


def test_tutor_prompt_answers_from_general_knowledge_but_demo_stays_strict():
    from data360.prompting import SYSTEM, TUTOR_NO_REFERENCE, TUTOR_SYSTEM, build_prompt

    tutor = build_prompt("tell me about AI and R connection", None, [], memory_on=False, tutor=True)
    assert tutor.system == TUTOR_SYSTEM and TUTOR_NO_REFERENCE in tutor.user
    assert "do not cover" not in tutor.user and "general knowledge anyway" in tutor.system
    demo = build_prompt("tell me about AI and R connection", None, [], memory_on=False)
    assert demo.system == SYSTEM and "The reference notes do not cover this question." in demo.user


def test_logo_is_small_and_original_is_ignored():
    from pathlib import Path

    from PIL import Image

    from data360.paths import LOGO_FILE, ROOT, logo

    assert logo() == str(LOGO_FILE) and Image.open(LOGO_FILE).size == (512, 512)
    assert LOGO_FILE.stat().st_size < 200_000
    assert "assets/data360_logo_full.png" in Path(ROOT / ".gitignore").read_text().splitlines()
