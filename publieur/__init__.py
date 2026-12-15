"""Agent Publieur : publication Telegram, rappels d'échéance et rectificatifs."""

from __future__ import annotations

import json
import re
import unicodedata

from commun import RACINE

CHEMIN_CONFIG = RACINE / "config" / "telegram.json"

# Sujets créés à l'installation d'un groupe. Les sujets par secteur (rubriques) sont créés automatiquement
# la première fois qu'une alerte de ce secteur est publiée (voir config/secteurs.json).
SUJETS = {
    "rappels": "⏰ Rappels",
}

# Mots reconnus dans le NOM du groupe Telegram -> territoire
MOTS_TERRITOIRES = {
    "EU": ["union europeenne", "union européenne"],
    "FR": ["france"],
    "UK": ["royaume-uni", "royaume uni", "united kingdom"],
    "DE": ["allemagne", "deutschland"],
    "ES": ["espagne", "espana", "españa"],
    "IT": ["italie", "italia"],
    "NL": ["pays-bas", "pays bas", "nederland"],
    "PL": ["pologne", "polska"],
    "CH": ["suisse", "schweiz", "svizzera"],
    "EUR": ["reste de l'europe", "reste de l europe", "reste europe"],
}


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower().replace("’", "'"))
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def territoire_du_nom(nom_groupe: str) -> str | None:
    n = _norm(nom_groupe)
    # « Reste de l'Europe » d'abord (il pourrait contenir un autre nom de pays)
    for code in ["EUR"] + [c for c in MOTS_TERRITOIRES if c != "EUR"]:
        if any(re.search(rf"(^|[^a-z]){re.escape(_norm(m))}($|[^a-z])", n) for m in MOTS_TERRITOIRES[code]):
            return code
    return None


def charger_config() -> dict:
    if CHEMIN_CONFIG.exists():
        return json.loads(CHEMIN_CONFIG.read_text(encoding="utf-8"))
    return {"territoires": {}, "admin_chat_id": None}


def enregistrer_config(cfg: dict) -> None:
    CHEMIN_CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
