"""Simulation de 365 jours : météo aléatoire + faux générateur (aucun appel réseau).

Le faux générateur imite un LLM « paresseux » qui propose souvent des conseils
déjà vus ou des paraphrases, parfois du JSON invalide, et tombe parfois en panne
(500 / 429). On mesure ce que le pipeline réel (catégories, similarité, régénération,
fallback, stockage) en fait.

    python scripts/simulate_year.py [--seed 42] [--days 365]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import tempfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meteo_assistant import generator as gen  # noqa: E402
from meteo_assistant.config import Settings  # noqa: E402
from meteo_assistant.main import Assistant  # noqa: E402
from meteo_assistant.sender import SendResult  # noqa: E402
from meteo_assistant.storage import Storage  # noqa: E402
from meteo_assistant.weather import simulated_weather  # noqa: E402

ACTIONS = ["préparez", "glissez", "pensez à", "essayez de", "prenez le temps de", "n'oubliez pas de", "prévoyez de"]
OBJECTS = {
    "santé et bien-être": ["faire 5 minutes d'étirements", "respirer profondément à la fenêtre", "marcher après le repas",
                           "vous coucher 20 minutes plus tôt", "faire une pause écran", "manger une soupe de légumes"],
    "vêtements": ["une écharpe légère", "des chaussettes en laine", "une veste coupe-vent", "un bonnet fin",
                  "des vêtements en lin", "une tenue en plusieurs couches"],
    "activités extérieures": ["une balade au parc", "un footing matinal", "un pique-nique", "une sortie vélo",
                              "une partie de pétanque", "une promenade sur la corniche"],
    "transport et déplacements": ["partir 10 minutes plus tôt", "vérifier vos pneus", "prendre le tramway",
                                  "covoiturer avec un collègue", "désembuer le pare-brise", "marcher jusqu'à l'arrêt suivant"],
    "hydratation": ["une gourde d'un litre", "une infusion froide à la menthe", "des fruits riches en eau",
                    "un rappel toutes les deux heures", "une carafe sur le bureau", "un verre d'eau au réveil"],
    "protection contre la pluie": ["un parapluie compact", "des chaussures imperméables", "une pochette étanche",
                                   "un sac de rechange", "une cape de pluie", "un plan B à l'abri"],
    "protection solaire/UV": ["une crème indice 50", "des lunettes filtrantes", "un chapeau à larges bords",
                              "une pause à l'ombre à midi", "un baume à lèvres SPF", "une chemise à manches longues"],
    "vie quotidienne": ["étendre le linge", "aérer la maison", "arroser les plantes le soir",
                        "préparer vos affaires la veille", "ouvrir les rideaux", "faire les courses tôt"],
}
MOMENTS = ["ce matin", "à midi", "cet après-midi", "en fin de journée", "ce soir", "avant de partir"]
PURPOSES = [
    "pour garder votre énergie jusqu'au dîner", "afin d'éviter les mauvaises surprises au bureau",
    "votre dos et vos articulations apprécieront", "c'est aussi bon pour le moral des enfants",
    "une habitude simple qui économise quelques dirhams", "idéal pour profiter du quartier sans stress",
    "vos voisins risquent de vous imiter", "rien de tel pour rester serein dans les embouteillages",
    "un petit rituel qui change vraiment la journée", "testé et approuvé par les marcheurs casablancais",
    "votre peau vous remerciera dans dix ans", "cela prend moins de deux minutes chrono",
    "parfait pour décompresser après le travail", "la météo du jour s'y prête particulièrement",
]
PLACES = [
    "sur la corniche", "au marché central", "près de la mosquée Hassan II", "dans le parc de la Ligue arabe",
    "au bureau", "à l'école des enfants", "dans le tramway", "au café du coin", "sur le balcon", "au Maarif",
    "à la salle de sport", "dans la voiture", "au jardin", "à la plage d'Ain Diab", "dans le hall de l'immeuble",
    "à la gare Casa-Port", "sur le chemin du travail", "dans la cuisine", "chez les grands-parents", "à la médina",
]


class LazyFakeLLM:
    """Faux LLM : reuse_rate (35 % par défaut) de reprise d'un ancien conseil, 3 % de JSON invalide, 2 % de 500, 1 % de 429."""

    def __init__(self, rng: random.Random, storage: Storage, reuse_rate: float = 0.35):
        self.rng, self.storage, self.reuse_rate = rng, storage, reuse_rate
        self.calls = 0

    def __call__(self, settings, system, user):
        self.calls += 1
        r = self.rng.random()
        if r < 0.02:
            raise gen.GeminiError("server", "HTTP 500 simulé")
        if r < 0.03:
            raise gen.GeminiError("quota", "HTTP 429 simulé")
        if r < 0.06:
            return "{json cassé"
        cat = user.split("Catégorie imposée pour le conseil : ")[1].splitlines()[0]
        previous = [a for a in self.storage_all() if a]
        if previous and self.rng.random() < self.reuse_rate:
            advice = self.rng.choice(previous)
            if self.rng.random() < 0.5:  # paraphrase légère
                advice = advice.replace("pensez à", "n'oubliez pas de").rstrip(".") + " !"
        else:
            advice = (f"{self.rng.choice(ACTIONS).capitalize()} {self.rng.choice(OBJECTS[cat])} "
                      f"{self.rng.choice(MOMENTS)} {self.rng.choice(PLACES)}, {self.rng.choice(PURPOSES)}.")
        return json.dumps({"weather_summary": "Résumé météo simulé du jour.", "advice": advice, "category": cat},
                          ensure_ascii=False)

    def storage_all(self):
        return self.storage.advices_since(date(2100, 1, 1), 365 * 200)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--days", type=int, default=365)
    ap.add_argument("--reuse-rate", type=float, default=0.35,
                    help="probabilité que le faux LLM recopie/paraphrase un ancien conseil")
    args = ap.parse_args()

    import logging

    sim_log = logging.getLogger("meteo_assistant")  # silence : la simulation ne pollue pas logs/assistant.log
    sim_log.addHandler(logging.NullHandler())
    sim_log.propagate = False

    rng = random.Random(args.seed)
    gen._sleep = lambda s: None  # pas d'attente réelle sur les 429 simulés
    tmp = Path(tempfile.mkdtemp()) / "simulation.db"
    settings = Settings(gemini_api_key="simulation", gemini_model="fake-llm", channel="console",
                        db_path=str(tmp), retry_wait_429=0)
    storage = Storage(tmp)
    llm = LazyFakeLLM(rng, storage, args.reuse_rate)
    sent = lambda s, t: SendResult(True, "console", "sim")  # noqa: E731

    start = date(2026, 1, 1)
    dup_blocked = invalid_json = 0
    consecutive_same = 0
    prev_cat = None
    attempts_hist = Counter()
    for i in range(args.days):
        day = start + timedelta(days=i)
        w = simulated_weather("Casablanca", day, rng)
        a = Assistant(settings, storage, weather_provider=lambda s, w=w: dict(w), transport=llm, sender=sent,
                      today=lambda d=day: d)
        res = a.run()
        dup_blocked += sum(1 for r in res["rejected"] if r["reason"] == "duplicate")
        invalid_json += sum(1 for r in res["rejected"] if r["reason"] == "invalid_json")
        attempts_hist[res["attempts"]] += 1
        consecutive_same += res["category"] == prev_cat
        prev_cat = res["category"]

    st = storage.stats()
    # Vérification indépendante : doublons restants dans ce qui a été ENVOYÉ
    from meteo_assistant.similarity import similarity

    advices = storage.advices_since(start + timedelta(days=args.days), args.days + 1)
    remaining_ai = 0
    rows = storage.history(start + timedelta(days=args.days), args.days + 1)
    ai_adv = [r["advice"] for r in rows if r["source"] == "ai"]
    for idx, adv in enumerate(ai_adv):
        if any(similarity(adv, other) > settings.similarity_threshold for other in ai_adv[idx + 1:]):
            remaining_ai += 1

    print("=" * 62)
    print(f" SIMULATION {args.days} JOURS (seed={args.seed}, reuse={args.reuse_rate:.0%}) - faux LLM, météo aléatoire")
    print("=" * 62)
    print(f"Messages enregistrés et envoyés         : {st['total']} (statuts : {st['by_status']})")
    print(f"Appels au faux LLM                      : {llm.calls}")
    print(f"Doublons/paraphrases bloqués (> {settings.similarity_threshold})  : {dup_blocked}")
    print(f"JSON invalides -> régénération          : {invalid_json}")
    print(f"Taux de fallback                        : {st['fallback_rate']:.1%} "
          f"({round(st['fallback_rate'] * st['total'])} jours)")
    print(f"Essais moyens par message               : {st['avg_attempts']}")
    print(f"Répartition des essais                  : {dict(sorted(attempts_hist.items()))}")
    print(f"Même catégorie deux jours de suite      : {consecutive_same}")
    print(f"Doublons IA restants dans l'historique  : {remaining_ai} / {len(ai_adv)}")
    print(f"Conseils distincts (texte exact)        : {len(set(advices))} / {len(advices)} "
          f"(les répétitions éventuelles viennent des modèles de texte du fallback)")
    print("\nRépartition des catégories :")
    for cat, n in st["by_category"].items():
        print(f"  {cat:<28} {n:>4}  {'#' * (n // 3)}")


if __name__ == "__main__":
    main()
