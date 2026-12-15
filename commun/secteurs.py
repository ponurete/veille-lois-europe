"""
Secteurs exclus (ex. agriculture) et rubriques par secteur (sujets Telegram), définis dans config/secteurs.json.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from commun import charger_config


def _sans_accents(t: str) -> str:
    t = unicodedata.normalize("NFD", (t or "").lower().replace("’", "'"))
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


@lru_cache(maxsize=1)
def config() -> dict:
    return charger_config("secteurs.json")


@lru_cache(maxsize=1)
def _motif_exclusion():
    mots = [re.escape(_sans_accents(m)) for m in config()["exclus"]["mots_titre"]]
    # Début de mot : « ovin » trouve « ovins » mais pas « province »
    return re.compile(r"(?<![a-z])(" + "|".join(mots) + r")")


# --- Secteurs exclus -----------------------------------------------------------

def exclu_par_titre(titre: str) -> str | None:
    """Raison de l'exclusion si le titre relève d'un secteur exclu, sinon None."""
    t = _sans_accents(titre)
    # Expressions qui citent l'agriculture sans en parler (nom d'un code de lois, d'un ministère…)
    for neutre in config()["exclus"].get("expressions_neutres", []):
        t = t.replace(_sans_accents(neutre), " ")
    m = _motif_exclusion().search(t)
    return f"secteur non suivi ({config()['exclus']['nom'].split(',')[0]}) : « {m[1]} »" if m else None


def exclu_par_analyse(analyse: dict) -> str | None:
    """Après analyse : exclu si TOUS les profils visés (avec un code d'activité) relèvent d'un secteur exclu,
    ou si tous les hashtags de secteur sont des secteurs exclus."""
    ex = config()["exclus"]
    secteurs = [h for h in analyse.get("hashtags", []) if h in _hashtags_secteur()]
    if any(h not in ex["hashtags"] for h in secteurs):
        return None          # le texte touche aussi un secteur suivi (ex. énergie, industrie) : on le garde
    codes = [v.get("code_naf") for v in analyse.get("visees", []) if v.get("code_naf")]
    if codes and all(c[:2] in ex["divisions_naf"] for c in codes):
        return "secteur non suivi (activités agricoles, de pêche ou forestières)"
    if secteurs:
        return "secteur non suivi (agriculture / pêche)"
    return None


@lru_cache(maxsize=1)
def _hashtags_secteur() -> set[str]:
    return set(charger_config("hashtags.json")["secteurs"])


def consigne_exclusion() -> str:
    return (f"Le lecteur ne suit PAS les secteurs suivants : {config()['exclus']['nom']}. Un texte qui concerne "
            f"principalement ces secteurs est \"ECARTE\".")


# --- Rubriques (sujets Telegram par secteur) --------------------------------------

def rubriques() -> list[dict]:
    return config()["rubriques"]


def nom_rubrique(cle: str) -> str:
    for r in rubriques():
        if r["cle"] == cle:
            return r["nom"]
    return nom_rubrique("general")


def cle_valide(cle) -> str | None:
    cle = str(cle or "").strip().lower()
    return cle if any(r["cle"] == cle for r in rubriques()) else None


def rubrique_par_defaut(analyse: dict) -> str:
    """Si l'IA n'a pas choisi : 1) thèmes transversaux (impôts, emploi) ; 2) code d'activité du profil le plus
    touché ; 3) autres hashtags ; 4) « général »."""
    for cle in ("fiscalite", "emploi"):
        r = next(x for x in rubriques() if x["cle"] == cle)
        if any(h in r["hashtags"] for h in analyse.get("hashtags", [])):
            return cle
    for v in analyse.get("visees", []):
        code = (v.get("code_naf") or "")[:2]
        if code:
            for r in rubriques():
                if code in r["divisions_naf"]:
                    return r["cle"]
    for h in analyse.get("hashtags", []):
        for r in rubriques():
            if h in r["hashtags"]:
                return r["cle"]
    return "general"


def liste_pour_ia() -> str:
    return "\n".join(f"- {r['cle']} : {r['nom']}" for r in rubriques())
