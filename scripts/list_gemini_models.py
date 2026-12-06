"""Liste les modèles Gemini qui supportent generateContent (pour vérifier GEMINI_MODEL).

    python scripts/list_gemini_models.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meteo_assistant.config import load_settings  # noqa: E402


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    s = load_settings()
    if not s.gemini_api_key:
        print("GEMINI_API_KEY est vide dans .env")
        return 1
    names, token = [], None
    while True:
        params = {"pageSize": 1000, **({"pageToken": token} if token else {})}
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                         headers={"x-goog-api-key": s.gemini_api_key}, params=params, timeout=20)
        if r.status_code != 200:
            print(f"Erreur HTTP {r.status_code} : {s.mask(r.text[:300])}")
            return 1
        data = r.json()
        names += [m["name"].removeprefix("models/") for m in data.get("models", [])
                  if "generateContent" in m.get("supportedGenerationMethods", [])]
        token = data.get("nextPageToken")
        if not token:
            break
    for n in sorted(names):
        print(("-> " if n == s.gemini_model else "   ") + n)
    print(f"\nGEMINI_MODEL actuel : {s.gemini_model} -> {'DISPONIBLE' if s.gemini_model in names else 'INTROUVABLE'}")
    return 0 if s.gemini_model in names else 1


if __name__ == "__main__":
    sys.exit(main())
