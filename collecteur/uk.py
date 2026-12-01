"""
Agent Collecteur — Royaume-Uni.

Source officielle, gratuite, sans clé : legislation.gov.uk (Archives nationales britanniques).
  - nouveaux textes : flux Atom https://www.legislation.gov.uk/new/data.feed (20 par page) ;
  - texte intégral : version HTML de chaque texte (…/made/data.xht).
"""

from __future__ import annotations

import datetime as dt
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import requests

from collecteur.france import html_en_texte

FLUX = "https://www.legislation.gov.uk/new/data.feed"
SITE = "https://www.legislation.gov.uk"
ENTETE = {"User-Agent": "VeilleLoisEurope/0.1 (projet personnel de veille reglementaire)"}
NS = {"a": "http://www.w3.org/2005/Atom"}
TIMEOUT = 60
PAGES = 3          # 60 derniers textes : largement assez entre deux exécutions

# Type de texte (dans l'adresse) -> nature en français
NATURES = {
    "ukpga": "Loi (Act du Parlement)",
    "uksi": "Règlement (Statutory Instrument)",
    "ukmo": "Ordonnance ministérielle",
    "asp": "Loi écossaise",
    "ssi": "Règlement écossais",
    "asc": "Loi galloise", "anaw": "Loi galloise",
    "wsi": "Règlement gallois",
    "nia": "Loi d'Irlande du Nord",
    "nisr": "Règlement d'Irlande du Nord",
    "nisro": "Règlement d'Irlande du Nord",
}
REGIONS = {"asp": "Écosse", "ssi": "Écosse", "asc": "Pays de Galles", "anaw": "Pays de Galles", "wsi": "Pays de Galles",
           "nia": "Irlande du Nord", "nisr": "Irlande du Nord", "nisro": "Irlande du Nord"}


class ErreurLegislationUK(Exception):
    pass


@dataclass
class TexteUK:
    ref: str              # ex. uksi/2026/1261
    titre: str
    nature: str
    date_publication: dt.date
    lien: str
    rectificatif: bool
    ref_origine: str | None


def _get(url: str, **kw) -> requests.Response:
    derniere = ""
    for essai in range(1, 4):
        try:
            r = requests.get(url, headers=ENTETE, timeout=TIMEOUT, **kw)
            if r.status_code == 200 and r.content:
                return r
            if r.status_code == 404:
                raise ErreurLegislationUK(f"{url} introuvable (404).")
            derniere = str(r.status_code)
        except requests.RequestException as e:
            derniere = e.__class__.__name__
        time.sleep(4 * essai)
    raise ErreurLegislationUK(f"{url} ne répond pas correctement ({derniere}).")


def _ref(url: str) -> str | None:
    m = re.search(r"legislation\.gov\.uk/(?:id/)?([a-z]+/\d{4}/\d+)", url or "")
    return m[1] if m else None


def analyser_flux(xml: bytes) -> list[TexteUK]:
    racine = ET.fromstring(xml)
    textes = []
    for e in racine.findall("a:entry", NS):
        ident = e.findtext("a:id", namespaces=NS) or ""
        titre = " ".join((e.findtext("a:title", namespaces=NS) or "").split())
        ref = _ref(ident)
        if not ref:
            continue
        type_ = ref.split("/")[0]
        try:
            date = dt.date.fromisoformat((e.findtext("a:updated", namespaces=NS) or "")[:10])
        except ValueError:
            continue
        rectif = "correction slip" in titre.lower() or ident.endswith(".pdf")
        nature = NATURES.get(type_, "Autre")
        if REGIONS.get(type_) and nature != "Autre":
            nature = f"{nature} — {REGIONS[type_]}"
        if rectif:
            lien = ident.replace("http://", "https://")
            textes.append(TexteUK(ref=f"{ref}/correction/{re.sub(r'[^0-9a-z_]', '', ident.rsplit('/', 1)[-1])}",
                                  titre=f"Rectificatif (Correction Slip) — {ref}", nature=nature, date_publication=date,
                                  lien=lien, rectificatif=True, ref_origine=ref))
        else:
            textes.append(TexteUK(ref=ref, titre=titre, nature=nature, date_publication=date,
                                  lien=f"{SITE}/{ref}", rectificatif=False, ref_origine=None))
    return textes


def derniers_textes() -> list[TexteUK]:
    tous, vus = [], set()
    for page in range(1, PAGES + 1):
        try:
            lot = analyser_flux(_get(FLUX, params={"page": page}).content)
        except ET.ParseError as e:
            raise ErreurLegislationUK(f"flux legislation.gov.uk illisible ({e}).")
        for t in lot:
            if t.ref not in vus:
                vus.add(t.ref)
                tous.append(t)
    return tous


def texte_complet(ref: str) -> dict:
    """Texte intégral (anglais). Les lois sont « enacted », les règlements « made »."""
    if "/correction/" in ref:
        return {"titre": "", "contenu": "Correction slip (rectificatif) publié au format PDF sur legislation.gov.uk.",
                "notice": "", "nor": ""}
    derniere = None
    for version in ("made", "enacted", ""):
        url = f"{SITE}/{ref}/{version + '/' if version else ''}data.xht"
        try:
            r = _get(url)
            break
        except ErreurLegislationUK as e:
            derniere = e
    else:
        raise derniere or ErreurLegislationUK(f"{ref} : texte indisponible.")
    texte = html_en_texte(r.content.decode("utf-8", "replace"))
    # La note explicative (Explanatory Note), en fin de texte, résume l'objet : on la met en « notice »
    m = re.search(r"EXPLANATORY NOTE(.*)$", texte, re.S | re.I)
    notice = m[1].strip()[:2500] if m else ""
    t = re.search(r"(The [^\n]{5,200}?(?:Regulations|Order|Rules|Act|Scheme)(?: \([^)\n]+\))? \d{4})", texte)
    return {"titre": t[1].strip() if t else "", "contenu": texte, "notice": notice, "nor": ""}


def extrait_pour_ia(contenu: str, limite: int) -> str:
    """Début (titre, entrée en vigueur, objet) + fin (note explicative) si le texte est long."""
    if len(contenu) <= limite:
        return contenu
    fin = contenu[-2000:]
    return contenu[:max(0, limite - len(fin) - 10)] + "\n[…]\n" + fin
