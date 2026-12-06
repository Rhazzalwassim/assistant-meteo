import json
from datetime import date

import pytest

from meteo_assistant.main import Assistant
from meteo_assistant.sender import SendResult
from meteo_assistant.storage import Storage

DAY = date(2026, 12, 6)


class Counter:
    def __init__(self, ok=True):
        self.calls, self.ok = [], ok

    def __call__(self, settings, text):
        self.calls.append(text)
        return SendResult(self.ok, settings.channel, "ID-1" if self.ok else None, None if self.ok else "boom")


def transport(settings, system, user):
    # Conseil dépendant de la catégorie demandée pour rester unique
    cat = user.split("Catégorie imposée pour le conseil : ")[1].splitlines()[0]
    return json.dumps({"weather_summary": "Ciel dégagé, 12 à 20 °C.",
                       "advice": f"Conseil original et précis pour la catégorie {cat} aujourd'hui.",
                       "category": cat}, ensure_ascii=False)


def make(settings, weather, sender=None, day=DAY):
    return Assistant(settings, Storage(settings.db_file), weather_provider=lambda s: dict(weather),
                     transport=transport, sender=sender or Counter(), today=lambda: day)


def test_full_run_sends_and_saves(settings, weather):
    sender = Counter()
    a = make(settings, weather, sender)
    res = a.run()
    assert res["status"] == "sent" and res["source"] == "ai"
    row = a.storage.get_by_date("2026-12-06")
    assert row["status"] == "sent" and row["provider_message_id"] == "ID-1" and row["weather_source"] == "open-meteo"
    assert len(sender.calls) == 1


def test_no_double_send_same_day(settings, weather):
    sender = Counter()
    a = make(settings, weather, sender)
    a.run()
    res = a.run()
    assert res["status"] == "already_sent" and len(sender.calls) == 1


def test_dry_run_neither_saves_nor_sends(settings, weather):
    sender = Counter()
    a = make(settings, weather, sender)
    res = a.run(dry_run=True)
    assert res["status"] == "dry_run" and res["text"]
    assert a.storage.get_by_date("2026-12-06") is None and not sender.calls


def test_approval_mode_pending_then_approve(settings, weather):
    settings.require_approval = True
    sender = Counter()
    a = make(settings, weather, sender)
    res = a.run()
    assert res["status"] == "pending" and not sender.calls
    assert a.storage.get_by_date("2026-12-06")["status"] == "pending"
    assert a.run()["status"] == "pending" and not sender.calls  # pas de régénération ni d'envoi
    res = a.approve()
    assert res["status"] == "sent" and len(sender.calls) == 1
    assert a.storage.get_by_date("2026-12-06")["status"] == "sent"
    assert a.approve()["status"] == "already_sent" and len(sender.calls) == 1


def test_send_failure_marks_failed_then_retry_resends_same_text(settings, weather):
    a = make(settings, weather, Counter(ok=False))
    assert a.run()["status"] == "failed"
    row = a.storage.get_by_date("2026-12-06")
    assert row["status"] == "failed"
    ok_sender = Counter()
    a.sender = ok_sender
    assert a.run()["status"] == "sent"
    assert ok_sender.calls == [row["text"]]


def test_weather_error_stops_cycle(settings, weather):
    from meteo_assistant.weather import WeatherError

    def down(s):
        raise WeatherError("down")

    a = Assistant(settings, Storage(settings.db_file), weather_provider=down, transport=transport,
                  sender=Counter(), today=lambda: DAY)
    assert a.run()["status"] == "weather_error"


def test_category_not_repeated_on_consecutive_days(settings, weather):
    from datetime import timedelta

    cats = []
    for i in range(10):
        d = DAY + timedelta(days=i)
        res = make(settings, weather, day=d).run()
        cats.append(res["category"])
    assert all(a != b for a, b in zip(cats, cats[1:]))


def test_log_file_has_no_secret(settings, weather, tmp_path):
    from meteo_assistant.config import setup_logging

    log_file = tmp_path / "assistant.log"
    setup_logging(settings, log_file=log_file)
    make(settings, weather).run()
    content = log_file.read_text(encoding="utf-8")
    assert "Catégorie choisie" in content and "Statut d'envoi" in content
    for secret in settings.secrets():
        assert secret not in content


@pytest.fixture(autouse=True)
def _reset_logging():
    yield
    import logging

    lg = logging.getLogger("meteo_assistant")
    for h in list(lg.handlers):
        lg.removeHandler(h)
        h.close()
    lg.propagate = True
