from datetime import date

import pytest

from meteo_assistant.storage import Storage


def rec(day, cat="vêtements", advice="conseil", status="pending", source="ai", weather=None):
    return {
        "date": day, "city": "Casablanca", "category": cat, "weather": weather or {"source": "open-meteo"},
        "text": f"msg {day}", "advice": advice, "similarity_max": 0.1, "attempts": 1,
        "source": source, "model": "m", "channel": "console", "status": status,
    }


def test_save_and_read(tmp_path):
    s = Storage(tmp_path / "h.db")
    s.save_message(rec("2026-12-06"))
    row = s.get_by_date("2026-12-06")
    assert row["category"] == "vêtements" and row["weather_source"] == "open-meteo"
    assert row["status"] == "pending" and row["sent_at"] is None


def test_date_unique_and_sent_is_protected(tmp_path):
    s = Storage(tmp_path / "h.db")
    s.save_message(rec("2026-12-06", advice="a"))
    s.save_message(rec("2026-12-06", advice="b"))  # remplace un pending
    assert s.get_by_date("2026-12-06")["advice"] == "b"
    s.update_status("2026-12-06", "sent", provider_message_id="ID-1")
    row = s.get_by_date("2026-12-06")
    assert row["status"] == "sent" and row["provider_message_id"] == "ID-1" and row["sent_at"]
    with pytest.raises(ValueError):
        s.save_message(rec("2026-12-06", advice="c"))


def test_windows_and_stats(tmp_path):
    s = Storage(tmp_path / "h.db")
    s.save_message(rec("2025-11-01", advice="très vieux"))
    s.save_message(rec("2026-11-01", cat="hydratation", advice="vieux", source="fallback"))
    s.save_message(rec("2026-12-05", advice="hier"))
    today = date(2026, 12, 6)
    assert s.advices_since(today, 365) == ["hier", "vieux"]
    assert [h["date"] for h in s.category_history(today, 30)] == ["2026-12-05"]
    assert s.last_advices(today, 2) == ["hier", "vieux"]
    st = s.stats()
    assert st["total"] == 3 and st["by_category"]["vêtements"] == 2
    assert st["fallback_rate"] == pytest.approx(1 / 3)
