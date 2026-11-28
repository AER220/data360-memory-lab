from datetime import datetime, timezone

from data360.navigation import ACADEMIC, PRODUCT, page_specs
from data360.product_ui import _chips, group_chats, source_list


def test_signed_in_users_get_only_product_pages():
    product = [title for _, title, _, _ in page_specs(PRODUCT)]
    assert product == ["Chat", "My memory", "Progress", "Settings"]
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
    assert groups == [("Today", ["a"]), ("Previous 7 days", ["b", "d"]), ("Older", ["c"])]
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
