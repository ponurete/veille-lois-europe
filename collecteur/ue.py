"""
Agent Collecteur — Union européenne.

Sources officielles, gratuites, sans clé :
  - liste des nouveaux actes : flux RSS EUR-Lex « Actes du Journal officiel L » (en français) ;
  - texte intégral : service Cellar de l'Office des publications de l'UE (base qui alimente EUR-Lex).
"""

from __future__ import annotations

import datetime as dt
import email.utils
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import requests

from collecteur.france import html_en_texte

FLUX_RSS = "https://eur-lex.europa.eu/FR/display-feed.rss?rssId=165"
CELLAR = "http://publications.europa.eu/resource/celex/{celex}"
LIEN_EURLEX = "https://eur-lex.europa.eu/legal-content/FR/TXT/?uri=CELEX:{celex}"
ENTETE = {"User-Agent": "VeilleLoisEurope/0.1 (projet personnel de veille reglementaire)"}
TIMEOUT = 60


class ErreurEurLex(Exception):
    pass


@dataclass
class ActeUE:
    celex: str
    titre: str
    nature: str
    date_publication: dt.date
    lien: str


def _get(url: str, **kw) -> requests.Response:
    derniere = ""
    for essai in range(1, 4):
        try:
            r = requests.get(url, headers={**ENTETE, **kw.pop("headers", {})}, timeout=TIMEOUT, **kw)
            if r.status_code == 200 and r.content:
                return r
            derniere = str(r.status_code)
        except requests.RequestException as e:
            derniere = e.__class__.__name__
        time.sleep(4 * essai)
    raise ErreurEurLex(f"{url} ne répond pas correctement ({derniere}).")


def nature_depuis_celex(celex: str, titre: str) -> str:
    """Le numéro CELEX indique le type : 3AAAA + R (règlement), L (directive), D (décision)…"""
    m = re.match(r"^([0-9])(\d{4})([A-Z]{1,2})", celex)
    if not m:
        return "Autre"
    secteur, lettre = m[1], m[3]
    t = titre.lower()
    if secteur == "2" or lettre == "A":
        return "Accord"
    if lettre == "R":
        return "Règlement d'exécution" if "d’exécution" in t or "d'exécution" in t else \
               "Règlement délégué" if "délégué" in t else "Règlement"
    if lettre == "L":
        return "Directive d'exécution" if "d’exécution" in t or "d'exécution" in t else \
               "Directive déléguée" if "délégu" in t else "Directive"
    if lettre == "D":
        return "Décision d'exécution" if "d’exécution" in t or "d'exécution" in t else \
               "Décision déléguée" if "délégu" in t else "Décision"
    return {"O": "Orientation", "H": "Recommandation", "C": "Communication", "Q": "Règlement intérieur"}.get(lettre, "Autre")


def est_rectificatif_celex(celex: str) -> bool:
    """Les rectificatifs ont un suffixe R(nn) : 32026R2202R(02)."""
    return bool(re.search(r"R\(\d+\)$", celex))


def celex_d_origine(celex: str) -> str:
    return re.sub(r"R\(\d+\)$", "", celex)


def analyser_flux(xml: bytes) -> list[ActeUE]:
    racine = ET.fromstring(xml)
    actes = []
    for it in racine.findall("./channel/item"):
        brut = (it.findtext("title") or "").strip()
        m = re.match(r"CELEX:([0-9A-Z()]+):?\s*(.*)$", brut, re.S)
        if not m:
            continue
        celex, titre = m[1], " ".join(m[2].split())
        try:
            date = email.utils.parsedate_to_datetime(it.findtext("pubDate")).date()
        except (TypeError, ValueError):
            continue
        actes.append(ActeUE(celex=celex, titre=titre, nature=nature_depuis_celex(celex, titre),
                            date_publication=date, lien=LIEN_EURLEX.format(celex=celex)))
    return actes


def derniers_actes() -> list[ActeUE]:
    try:
        return analyser_flux(_get(FLUX_RSS).content)
    except ET.ParseError as e:
        raise ErreurEurLex(f"flux EUR-Lex illisible ({e}).")


def texte_complet(celex: str) -> dict:
    """Texte intégral en français depuis Cellar. Renvoie titre, contenu (texte brut complet)."""
    r = _get(CELLAR.format(celex=celex), headers={"Accept": "application/xhtml+xml, text/html;q=0.9",
                                                    "Accept-Language": "fra"}, allow_redirects=True)
    if "html" not in r.headers.get("content-type", ""):
        raise ErreurEurLex(f"{celex} : texte HTML indisponible ({r.headers.get('content-type')}).")
    texte = html_en_texte(r.content.decode("utf-8", "replace"))
    texte = re.sub(r"^\S+\.fmx\.xml\s*", "", texte)              # nom de fichier technique en tête
    titre = ""
    m = re.search(r"((RÈGLEMENT|DIRECTIVE|DÉCISION)[^\n]{0,40}\(UE[^\n]*\n[^\n]*\n?[^\n]*)", texte)
    if m:
        titre = " ".join(m[1].split())[:400]
    return {"titre": titre, "contenu": texte, "notice": "", "nor": ""}


def extrait_pour_ia(contenu: str, limite: int) -> str:
    """Les actes européens sont longs : on garde le début (titre, premiers considérants), le dispositif
    (après « A ADOPTÉ… ») et TOUJOURS la fin (entrée en vigueur, dates d'application)."""
    if len(contenu) <= limite:
        return contenu
    fin = contenu[-2500:]
    m = re.search(r"(ONT|A) ADOPTÉ (LE PRÉSENT|LA PRÉSENTE)[^\n]*", contenu)
    debut = contenu[:1500]
    if m:
        dispositif = contenu[m.start():len(contenu) - 2500]
        reste = max(0, limite - len(debut) - len(fin) - 20)
        return debut + "\n[…]\n" + dispositif[:reste] + "\n[…]\n" + fin
    reste = max(0, limite - len(fin) - 10)
    return contenu[:reste] + "\n[…]\n" + fin
