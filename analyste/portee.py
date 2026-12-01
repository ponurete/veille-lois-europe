"""
Portée géographique d'un acte de l'Union européenne : tous les États membres, ou seulement certains.

Méthode fiable, d'abord par le programme :
  1) la phrase officielle des destinataires (« La République italienne est destinataire de la présente
     décision », « Les États membres sont destinataires… ») ;
  2) les règlements sont « directement applicables dans tout État membre » ;
  3) à défaut, la liste proposée par l'IA, acceptée seulement si chaque pays est un État membre réellement
     cité dans le texte.
"""

from __future__ import annotations

import re

ETATS_MEMBRES = {
    "Allemagne": r"république fédérale d'allemagne|allemagne",
    "Autriche": r"république d'autriche|autriche",
    "Belgique": r"royaume de belgique|belgique",
    "Bulgarie": r"république de bulgarie|bulgarie",
    "Chypre": r"république de chypre|chypre",
    "Croatie": r"république de croatie|croatie",
    "Danemark": r"royaume de danemark|danemark",
    "Espagne": r"royaume d'espagne|espagne",
    "Estonie": r"république d'estonie|estonie",
    "Finlande": r"république de finlande|finlande",
    "France": r"république française|france",
    "Grèce": r"république hellénique|grèce",
    "Hongrie": r"hongrie",
    "Irlande": r"irlande(?! du nord)",
    "Italie": r"république italienne|italie",
    "Lettonie": r"république de lettonie|lettonie",
    "Lituanie": r"république de lituanie|lituanie",
    "Luxembourg": r"grand-duché de luxembourg|luxembourg",
    "Malte": r"république de malte|malte",
    "Pays-Bas": r"royaume des pays-bas|pays-bas",
    "Pologne": r"république de pologne|pologne",
    "Portugal": r"république portugaise|portugal",
    "Roumanie": r"roumanie",
    "Slovaquie": r"république slovaque|slovaquie",
    "Slovénie": r"république de slovénie|slovénie",
    "Suède": r"royaume de suède|suède",
    "Tchéquie": r"république tchèque|tchéquie",
}
_MOTIFS = {nom: re.compile(rf"\b({m})\b", re.I) for nom, m in ETATS_MEMBRES.items()}
TOUS = "les 27 États membres de l'UE"


def _norm(t: str) -> str:
    return (t or "").replace("’", "'").replace(" ", " ")


def pays_cites(texte: str) -> list[str]:
    t = _norm(texte)
    return [nom for nom, m in _MOTIFS.items() if m.search(t)]


def portee_ue(contenu: str, proposition_ia=None) -> list[str]:
    """Renvoie [] si l'acte vaut pour tous les États membres, sinon la liste des pays concernés."""
    t = _norm(contenu)
    # 1) Phrase officielle des destinataires (en fin de décision)
    phrases = re.findall(r"[^.]{0,400}\bdestinataires?\b[^.]{0,400}", t, re.I)
    for p in reversed(phrases):          # la vraie formule est à la fin du texte
        if re.search(r"présente (décision|directive)", p, re.I):
            if re.search(r"\bles états membres\b", p, re.I):
                return []
            cites = pays_cites(p)
            if cites:
                return cites
    # 2) Règlement : applicable dans tous les États membres
    if re.search(r"directement applicable dans (tout|chaque|l'ensemble des) états? membres?", t, re.I):
        return []
    # 3) Proposition de l'IA, vérifiée
    if isinstance(proposition_ia, list) and proposition_ia:
        cites_dans_texte = set(pays_cites(t))
        retenus = []
        for p in proposition_ia:
            for nom in ETATS_MEMBRES:
                if _MOTIFS[nom].fullmatch(_norm(str(p)).strip()) or str(p).strip().lower() == nom.lower():
                    if nom in cites_dans_texte and nom not in retenus:
                        retenus.append(nom)
        return retenus
    return []


def libelle_portee(pays: list[str]) -> str:
    if not pays:
        return TOUS
    return "uniquement " + ", ".join(pays)
