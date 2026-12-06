from datetime import date

from meteo_assistant import categories as c
from meteo_assistant.config import mask_secrets
from meteo_assistant.similarity import is_duplicate, normalize, similarity

TODAY = date(2026, 12, 6)


def W(**kw):
    base = {"date": "2026-12-06", "temp_max": 20, "rain_prob": 0, "rain_mm": 0, "uv_max": 2}
    base.update(kw)
    return base


# ------------------------------------------------------------------ catégories
def test_rain_category_only_when_rainy():
    assert c.RAIN not in c.valid_categories(W(rain_prob=30, rain_mm=0.5))
    assert c.RAIN in c.valid_categories(W(rain_prob=40))
    assert c.RAIN in c.valid_categories(W(rain_prob=0, rain_mm=1.0))


def test_uv_category_only_when_uv_high_and_known():
    assert c.UV not in c.valid_categories(W(uv_max=4.9))
    assert c.UV in c.valid_categories(W(uv_max=5))
    assert c.UV not in c.valid_categories(W(uv_max=None))


def test_hot_day_prioritizes_hydration():
    cat, reason = c.choose_category(W(temp_max=31), [], TODAY)
    assert cat == c.HYDRATION
    assert "prioritaire" in reason


def test_hot_day_but_hydration_yesterday_picks_other():
    hist = [{"date": "2026-12-05", "category": c.HYDRATION}]
    cat, _ = c.choose_category(W(temp_max=31), hist, TODAY)
    assert cat != c.HYDRATION


def test_rainy_day_picks_least_used_including_rain():
    # Toutes les catégories "toujours valides" ont déjà servi ; la pluie jamais
    hist = [
        {"date": f"2026-11-{d:02d}", "category": cat}
        for d, cat in zip(range(10, 16), [c.HEALTH, c.CLOTHES, c.OUTDOOR, c.TRANSPORT, c.HYDRATION, c.DAILY])
    ]
    cat, _ = c.choose_category(W(rain_prob=80), hist, TODAY)
    assert cat == c.RAIN


def test_never_same_as_yesterday():
    # La veille = catégorie la moins utilisée par ailleurs -> doit être exclue
    hist = [{"date": "2026-12-05", "category": c.HEALTH}] + [
        {"date": f"2026-11-{d:02d}", "category": cat}
        for d, cat in zip(range(10, 20), [c.CLOTHES, c.OUTDOOR, c.TRANSPORT, c.HYDRATION, c.DAILY] * 2)
    ]
    cat, _ = c.choose_category(W(), hist, TODAY)
    assert cat != c.HEALTH


def test_old_history_outside_30_days_ignored():
    hist = [{"date": "2026-10-01", "category": c.HEALTH} for _ in range(5)]
    cat, _ = c.choose_category(W(), hist, TODAY)
    assert cat == c.HEALTH  # tout est à 0 sur 30 j -> ordre canonique


def test_choice_is_deterministic():
    hist = [{"date": "2026-12-01", "category": c.CLOTHES}]
    assert c.choose_category(W(uv_max=7), hist, TODAY) == c.choose_category(W(uv_max=7), hist, TODAY)


# ------------------------------------------------------------------ similarité
def test_normalize_removes_accents_and_stopwords():
    assert normalize("Pensez à boire de l'eau, même à l'école !") == "pensez boire eau ecole"


def test_exact_duplicate():
    a = "Pensez à boire un grand verre d'eau avant de sortir."
    dup, score, closest = is_duplicate(a, ["autre chose", a], 0.55)
    assert dup and score == 1.0 and closest == a


def test_close_paraphrase_rejected():
    old = "Pensez à boire un grand verre d'eau avant de sortir ce matin."
    new = "Avant de sortir ce matin, pensez à boire un bon grand verre d'eau !"
    dup, score, _ = is_duplicate(new, [old], 0.55)
    assert dup, score


def test_different_advice_accepted():
    old = "Pensez à boire un grand verre d'eau avant de sortir ce matin."
    new = "Profitez de la pause déjeuner pour marcher dix minutes au soleil du parc."
    dup, score, _ = is_duplicate(new, [old], 0.55)
    assert not dup and score < 0.3


def test_similarity_symmetric_and_bounded():
    a, b = "Prenez un parapluie compact", "Un parapluie compact dans le sac"
    assert similarity(a, b) == similarity(b, a)
    assert 0 <= similarity(a, b) <= 1


# ------------------------------------------------------------------ config
def test_mask_secrets():
    txt = "erreur https://x/y?appid=SECRET123&lang=fr et SECRET123 et /bot123:ABC_def/sendMessage"
    out = mask_secrets(txt, ["SECRET123"])
    assert "SECRET123" not in out and "ABC_def" not in out
