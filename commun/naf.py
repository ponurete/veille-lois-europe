"""Nomenclature officielle NAF rév. 2 (INSEE) : 732 sous-classes avec leur libellé."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from commun import charger_config


@lru_cache(maxsize=1)
def table() -> dict[str, str]:
    return charger_config("naf.json")["sous_classes"]


def libelle(code: str | None) -> str | None:
    return table().get(code or "")


def existe(code: str | None) -> bool:
    return libelle(code) is not None


def _racines(texte: str) -> set[str]:
    t = unicodedata.normalize("NFD", texte.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    mots = re.findall(r"[a-z]{4,}", t)
    vides = {"autres", "dans", "pour", "avec", "sans", "moins", "plus", "salaries", "entreprises",
             "activites", "services", "petites", "grandes", "taille", "independants", "france"}
    return {m[:5] for m in mots if m not in vides}


def candidats(code_suggere: str | None, profil: str, maxi: int = 60) -> list[tuple[str, str]]:
    """Codes plausibles pour un profil : toute la division du code proposé par l'IA
    + les codes dont le libellé partage des mots avec le profil."""
    t = table()
    choix: dict[str, str] = {}
    if code_suggere and len(code_suggere) >= 2:
        for c, l in t.items():
            if c[:2] == code_suggere[:2]:
                choix[c] = l
    racines = _racines(profil)
    if racines:
        scores = []
        for c, l in t.items():
            commun = racines & _racines(l)
            if commun:
                scores.append((len(commun), c, l))
        for _, c, l in sorted(scores, key=lambda x: -x[0])[:25]:
            choix.setdefault(c, l)
    return sorted(choix.items())[:maxi]
