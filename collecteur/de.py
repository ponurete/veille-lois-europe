"""
Agent Collecteur — Allemagne.

Source officielle, gratuite, sans clé : Bundesgesetzblatt électronique (recht.bund.de, ministère fédéral
de la Justice), partie I (lois et règlements fédéraux).
  - nouveaux textes : flux RSS officiel de la partie I ;
  - texte intégral : PDF officiel (« Regelungstext »), dont le texte est extrait.
"""

from __future__ import annotations

import datetime as dt
import io
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import requests

FLUX = "https://www.recht.bund.de/rss/feeds/rss_bgbl-1.xml?nn=211452"
PDF = "https://www.recht.bund.de/bgbl/1/{annee}/{numero}/regelungstext.pdf?__blob=publicationFile&v=1"
ENTETE = {"User-Agent": "VeilleLoisEurope/0.1 (projet personnel de veille reglementaire)"}
META = "{http://recht.bund.de/rss/meta}"
TIMEOUT = 60
FENETRE_JOURS = 10        # le flux remonte à un an : on ne lit que les textes récents

NATURES = {"Gesetz": "Loi (Gesetz)", "Verordnung": "Règlement (Verordnung)", "Sonstiges": "Autre"}


class ErreurBGBl(Exception):
    pass


@dataclass
class TexteDE:
    ref: str              # ex. bgbl-1/2026/355
    titre: str
    nature: str
    date_publication: dt.date
    lien: str
    auteur: str


def _get(url: str) -> requests.Response:
    derniere = ""
    for essai in range(1, 4):
        try:
            r = requests.get(url, headers=ENTETE, timeout=TIMEOUT)
            if r.status_code == 200 and r.content:
                return r
            derniere = str(r.status_code)
        except requests.RequestException as e:
            derniere = e.__class__.__name__
        time.sleep(4 * essai)
    raise ErreurBGBl(f"{url} ne répond pas correctement ({derniere}).")


def analyser_flux(xml: bytes, depuis: dt.date | None = None) -> list[TexteDE]:
    racine = ET.fromstring(xml)
    textes = []
    for it in racine.findall("./channel/item"):
        lien = (it.findtext("link") or "").strip()
        m = re.search(r"(bgbl-1/\d{4}/\d+)", lien)
        if not m:
            continue
        try:
            date = dt.date.fromisoformat((it.findtext("pubDate") or "")[:10])
        except ValueError:
            continue
        if depuis and date < depuis:
            continue
        typ = (it.findtext(META + "typ") or "").strip()
        textes.append(TexteDE(ref=m[1], titre=" ".join((it.findtext("title") or "").split()),
                              nature=NATURES.get(typ, "Autre"), date_publication=date, lien=lien,
                              auteur=(it.findtext(META + "initiant") or "").strip()))
    return textes


def derniers_textes(aujourd_hui: dt.date | None = None) -> list[TexteDE]:
    aujourd_hui = aujourd_hui or dt.date.today()
    try:
        return analyser_flux(_get(FLUX).content, depuis=aujourd_hui - dt.timedelta(days=FENETRE_JOURS))
    except ET.ParseError as e:
        raise ErreurBGBl(f"flux du Bundesgesetzblatt illisible ({e}).")


def texte_complet(ref: str) -> dict:
    """Texte intégral extrait du PDF officiel."""
    from pypdf import PdfReader
    _, annee, numero = ref.split("/")
    r = _get(PDF.format(annee=annee, numero=numero))
    try:
        pdf = PdfReader(io.BytesIO(r.content))
        texte = "\n".join(p.extract_text() or "" for p in pdf.pages)
    except Exception as e:
        raise ErreurBGBl(f"{ref} : PDF illisible ({e.__class__.__name__}).")
    texte = re.sub(r"[ \t]+", " ", texte)
    texte = re.sub(r"\n\s*\n+", "\n", texte).strip()
    if len(texte) < 200:
        raise ErreurBGBl(f"{ref} : texte du PDF vide ou trop court.")
    return {"titre": "", "contenu": texte, "notice": "", "nor": ""}


def extrait_pour_ia(contenu: str, limite: int) -> str:
    """Début (titre, objet, premiers articles) + fin (« Inkrafttreten » = entrée en vigueur)."""
    if len(contenu) <= limite:
        return contenu
    fin = contenu[-2500:]
    return contenu[:max(0, limite - len(fin) - 10)] + "\n[…]\n" + fin
