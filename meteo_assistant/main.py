"""Orchestration + CLI.

    python -m meteo_assistant.main run [--dry-run] [--fake-weather]
    python -m meteo_assistant.main schedule
    python -m meteo_assistant.main approve
    python -m meteo_assistant.main history --days 30
    python -m meteo_assistant.main stats
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from dataclasses import replace
from datetime import date, datetime
from typing import Callable
from zoneinfo import ZoneInfo

from .categories import choose_category
from .config import Settings, load_settings, setup_logging
from .generator import GenerationResult, generate_message
from .sender import SendResult, send_message, whatsapp_window_warning
from .storage import Storage
from .weather import WeatherError, get_weather, simulated_weather

log = logging.getLogger("meteo_assistant.main")


class Assistant:
    def __init__(self, settings: Settings, storage: Storage | None = None,
                 weather_provider: Callable[[Settings], dict] | None = None,
                 transport=None, sender: Callable[[Settings, str], SendResult] | None = None,
                 today: Callable[[], date] | None = None):
        self.settings = settings
        self.storage = storage or Storage(settings.db_file)
        self.weather_provider = weather_provider or get_weather
        self.transport = transport
        self.sender = sender or send_message
        self.today = today or (lambda: datetime.now(ZoneInfo(settings.timezone)).date())

    # ------------------------------------------------------------ cycle complet
    def run(self, dry_run: bool = False) -> dict:
        t0 = time.perf_counter()
        day = self.today()
        iso = day.isoformat()
        log.info("===== Cycle du %s (dry_run=%s, channel=%s) =====", iso, dry_run, self.settings.channel)

        existing = self.storage.get_by_date(iso)
        if not dry_run and existing:
            if existing["status"] == "sent":
                log.info("Déjà envoyé aujourd'hui (%s) : rien à faire", iso)
                return {"status": "already_sent", "text": existing["text"]}
            if existing["status"] == "pending":
                log.info("Message du jour en attente d'approbation")
                return {"status": "pending", "text": existing["text"]}
            # approved / failed : on renvoie le message déjà validé, sans régénérer
            log.info("Message du jour existant (status=%s) : nouvel envoi", existing["status"])
            return self._deliver(iso, existing["text"], t0)

        try:
            weather = self.weather_provider(self.settings)
        except WeatherError as exc:
            log.error("Cycle interrompu : %s (durée %.2f s)", exc, time.perf_counter() - t0)
            return {"status": "weather_error", "error": str(exc)}
        weather["date"] = iso
        log.info("Météo (%s) : %s", weather.get("source"), json.dumps(weather, ensure_ascii=False))

        category, reason = choose_category(weather, self.storage.category_history(day, 30), day)
        log.info("Catégorie choisie : %s (%s)", category, reason)

        res: GenerationResult = generate_message(
            self.settings, weather, category,
            recent=self.storage.last_advices(day, 20),
            previous_365=self.storage.advices_since(day, 365),
            transport=self.transport,
        )
        log.info("Génération : source=%s, angle=%s, essais=%d, similarité max=%.3f, rejetés=%d",
                 res.source, res.angle, res.attempts, res.similarity_max, len(res.rejected))

        out = {"date": iso, "category": category, "weather": weather, "text": res.text, "advice": res.advice,
               "source": res.source, "attempts": res.attempts, "similarity_max": res.similarity_max,
               "angle": res.angle, "rejected": res.rejected}
        if dry_run:
            log.info("Dry-run : ni enregistrement ni envoi (durée %.2f s)", time.perf_counter() - t0)
            return {"status": "dry_run", **out}

        self.storage.save_message({
            "date": iso, "city": self.settings.city_name, "category": category, "weather": weather,
            "text": res.text, "advice": res.advice, "similarity_max": res.similarity_max,
            "attempts": res.attempts, "source": res.source, "model": res.model,
            "channel": None, "status": "pending",  # channel = canaux où l'envoi a réussi
        })
        if self.settings.require_approval:
            log.info("REQUIRE_APPROVAL=true : message enregistré en 'pending' (durée %.2f s)", time.perf_counter() - t0)
            return {"status": "pending", **out}
        return {**out, **self._deliver(iso, res.text, t0)}

    def approve(self) -> dict:
        iso = self.today().isoformat()
        rec = self.storage.get_by_date(iso)
        if not rec:
            return {"status": "nothing", "error": f"Aucun message pour le {iso}"}
        if rec["status"] == "sent":
            return {"status": "already_sent", "text": rec["text"]}
        if rec["status"] not in ("pending", "failed", "approved"):
            return {"status": rec["status"]}
        self.storage.update_status(iso, "approved")
        log.info("Message du %s approuvé", iso)
        return self._deliver(iso, rec["text"], time.perf_counter())

    def _deliver(self, iso: str, text: str, t0: float) -> dict:
        """Envoie sur les canaux de CHANNEL qui n'ont pas encore reçu le message du jour.
        Si un canal échoue, le statut reste « failed » et l'exécution suivante ne renvoie qu'aux canaux manquants."""
        rec = self.storage.get_by_date(iso) or {}
        done = [c for c in (rec.get("channel") or "").split(",") if c] if rec.get("status") == "failed" else []
        remaining = [c for c in self.settings.channels if c not in done]
        if done:
            log.info("Déjà reçu sur %s : envoi seulement sur %s", ",".join(done), ",".join(remaining) or "-")
        if remaining:
            result = self.sender(replace(self.settings, channel=",".join(remaining)), text)
        else:
            result = SendResult(True, "", None)
        if result.ok:
            succeeded = remaining
        elif len(remaining) > 1:
            succeeded = [c for c in result.channel.split(",") if c in remaining]
        else:
            succeeded = []
        status = "sent" if result.ok else "failed"
        channels = ",".join(done + succeeded)
        self.storage.update_status(iso, status, result.provider_message_id, channels)
        log.info("Statut d'envoi : %s (canaux réussis : %s, id=%s) - durée totale %.2f s",
                 status, channels or "aucun", result.provider_message_id, time.perf_counter() - t0)
        return {"status": status, "text": text, "provider_message_id": result.provider_message_id,
                "error": result.error, "channels": channels}


# ====================================================================== CLI
def _print_result(res: dict, settings: Settings) -> None:
    status = res.get("status")
    if res.get("text"):
        print("\n" + "-" * 60 + "\n" + res["text"] + "\n" + "-" * 60)
    if "category" in res:
        w = res["weather"]
        print(f"Météo ({w.get('source')}) : {w.get('description')}, {w.get('temp_min')}–{w.get('temp_max')} °C, "
              f"pluie {w.get('rain_prob')} % / {w.get('rain_mm')} mm, UV {w.get('uv_max')}")
        print(f"Catégorie : {res['category']} | angle : {res.get('angle')} | source : {res['source']} | "
              f"essais : {res['attempts']} | similarité max : {res['similarity_max']:.3f} | "
              f"rejetés : {len(res.get('rejected', []))}")
    messages = {
        "dry_run": "DRY-RUN : rien n'a été enregistré ni envoyé.",
        "already_sent": "Un message a déjà été envoyé aujourd'hui : rien à faire.",
        "pending": "Message en attente d'approbation. Validez-le avec : python -m meteo_assistant.main approve",
        "sent": f"Message envoyé via {res.get('channels') or settings.channel} (id : {res.get('provider_message_id')}).",
        "failed": f"ÉCHEC de l'envoi : {settings.mask(res.get('error') or '')}"
                  + (f" (déjà reçu sur : {res['channels']})" if res.get("channels") else ""),
        "weather_error": f"ÉCHEC météo : {res.get('error')}",
        "nothing": res.get("error"),
    }
    print(messages.get(status, f"Statut : {status}"))


def cmd_schedule(settings: Settings) -> None:
    from apscheduler.schedulers.blocking import BlockingScheduler
    from apscheduler.triggers.cron import CronTrigger

    tz = ZoneInfo(settings.timezone)
    assistant = Assistant(settings)

    def job():
        try:
            _print_result(assistant.run(), settings)
        except Exception:  # noqa: BLE001 - le planificateur ne doit jamais s'arrêter
            log.exception("Erreur inattendue pendant le cycle planifié")

    # Rattrapage au démarrage : l'heure est passée et rien n'a été envoyé aujourd'hui
    now = datetime.now(tz)
    rec = assistant.storage.get_by_date(now.date().isoformat())
    if (now.hour, now.minute) >= (settings.send_hour, settings.send_minute) and (not rec or rec["status"] == "failed"):
        log.info("Démarrage après l'heure d'envoi sans message envoyé : rattrapage immédiat")
        job()

    sched = BlockingScheduler(timezone=tz)
    sched.add_job(job, CronTrigger(hour=settings.send_hour, minute=settings.send_minute, timezone=tz),
                  id="daily_weather", misfire_grace_time=3 * 3600, coalesce=True, max_instances=1)
    print(f"Planificateur lancé : envoi chaque jour à {settings.send_hour:02d}:{settings.send_minute:02d} "
          f"({settings.timezone}). Ctrl+C pour arrêter.")
    log.info("Planificateur démarré (%02d:%02d %s)", settings.send_hour, settings.send_minute, settings.timezone)
    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        log.info("Planificateur arrêté")


def cmd_history(settings: Settings, days: int) -> None:
    storage = Storage(settings.db_file)
    rows = storage.history(datetime.now(ZoneInfo(settings.timezone)).date(), days)
    if not rows:
        print(f"Aucun message sur les {days} derniers jours.")
        return
    for r in rows:
        print(f"{r['date']} | {r['status']:<8} | {r['source']:<8} | {r['category']:<26} | "
              f"essais {r['attempts']} | sim {r['similarity_max'] or 0:.2f}\n    {r['advice']}")


def cmd_stats(settings: Settings) -> None:
    st = Storage(settings.db_file).stats()
    print(f"Messages enregistrés : {st['total']}")
    print(f"Par statut          : {st['by_status']}")
    print(f"Taux de fallback    : {st['fallback_rate']:.1%}")
    print(f"Essais moyens       : {st['avg_attempts']}")
    print("Répartition par catégorie :")
    for cat, n in st["by_category"].items():
        print(f"  {cat:<28} {n:>4}")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # emojis/accents sous Windows
        except (AttributeError, ValueError):
            pass

    parser = argparse.ArgumentParser(prog="meteo_assistant", description="Assistant météo quotidien intelligent")
    sub = parser.add_subparsers(dest="command", required=True)
    p_run = sub.add_parser("run", help="exécute le cycle complet une fois maintenant")
    p_run.add_argument("--dry-run", action="store_true", help="génère et affiche sans envoyer ni enregistrer")
    p_run.add_argument("--fake-weather", action="store_true", help="météo simulée (aucun appel météo)")
    sub.add_parser("schedule", help="envoi quotidien planifié (APScheduler)")
    sub.add_parser("approve", help="envoie le message 'pending' du jour")
    p_hist = sub.add_parser("history", help="affiche l'historique")
    p_hist.add_argument("--days", type=int, default=30)
    sub.add_parser("stats", help="statistiques")
    args = parser.parse_args(argv)

    settings = load_settings()
    setup_logging(settings)

    if args.command in ("run", "schedule", "approve"):
        warning = whatsapp_window_warning(settings)
        if warning:
            print(warning)
            log.warning(warning)

    if args.command == "run":
        provider = (lambda s: simulated_weather(s.city_name)) if args.fake_weather else None
        res = Assistant(settings, weather_provider=provider).run(dry_run=args.dry_run)
        _print_result(res, settings)
        return 0 if res["status"] in ("dry_run", "sent", "pending", "already_sent") else 1
    if args.command == "approve":
        res = Assistant(settings).approve()
        _print_result(res, settings)
        return 0 if res["status"] in ("sent", "already_sent") else 1
    if args.command == "schedule":
        cmd_schedule(settings)
    elif args.command == "history":
        cmd_history(settings, args.days)
    elif args.command == "stats":
        cmd_stats(settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
