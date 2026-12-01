"""
Agent Collecteur — Espagne.

Source officielle, gratuite, sans clé : API de données ouvertes du BOE (Boletín Oficial del Estado).
  - sommaire de chaque jour : https://www.boe.es/datosabiertos/api/boe/sumario/AAAAMMJJ ;
  - texte intégral et métadonnées (dont la date d'entrée en vigueur officielle) : …/diario_boe/xml.php?id=…
On garde la section I (« Disposiciones generales » : lois, décrets, arrêtés) et, dans la section III,
les conventions collectives (« Convenios colectivos »).
"""

from __future__ import annotations

import datetime as dt
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import requests

from collecteur.france import html_en_texte

SOMMAIRE = "https://www.boe.es/datosabiertos/api/boe/sumario/{date}"
XML = "https://www.boe.es/diario_boe/xml.php?id={ident}"
HTML = "https://www.boe.es/diario_boe/txt.php?id={ident}"
ENTETE = {"User-Agent": "VeilleLoisEurope/0.1 (projet personnel de veille reglementaire)", "Accept": "application/json"}
TIMEOUT = 60
JOURS = 3            # sommaires des 3 derniers jours (rattrapage si une exécution a été manquée)

NATURES = [  # (début du titre, nature en français) — du plus précis au plus général
    ("Ley Orgánica", "Loi organique (Ley Orgánica)"),
    ("Real Decreto-ley", "Décret-loi royal (Real Decreto-ley)"),
    ("Real Decreto Legislativo", "Décret législatif royal"),
    ("Real Decreto", "Décret royal (Real Decreto)"),
    ("Decreto-ley", "Décret-loi régional"),
    ("Decreto Legislativo", "Décret législatif régional"),
    ("Decreto", "Décret (Decreto)"),
    ("Ley", "Loi (Ley)"),
    ("Orden", "Arrêté ministériel (Orden)"),
    ("Resolución", "Résolution (Resolución)"),
    ("Instrucción", "Instruction"),
    ("Circular", "Circulaire"),
    ("Acuerdo", "Accord (Acuerdo)"),
    ("Corrección de errores", "Rectificatif (Corrección de errores)"),
]


class ErreurBOE(Exception):
    pass


@dataclass
class TexteES:
    ident: str           # ex. BOE-A-2026-25183
    titre: str
    nature: str
    date_publication: dt.date
    lien: str
    region: str | None   # communauté autonome, si texte régional


def _get(url: str, headers: dict | None = None) -> requests.Response | None:
    derniere = ""
    for essai in range(1, 4):
        try:
            r = requests.get(url, headers=headers or ENTETE, timeout=TIMEOUT)
            if r.status_code == 404:
                return None                       # pas de BOE ce jour-là
            if r.status_code == 200 and r.content:
                return r
            derniere = str(r.status_code)
        except requests.RequestException as e:
            derniere = e.__class__.__name__
        time.sleep(4 * essai)
    raise ErreurBOE(f"{url} ne répond pas correctement ({derniere}).")


def _liste(x) -> list:
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def nature_depuis_titre(titre: str, convention: bool = False) -> str:
    if convention:
        return "Convention collective (Convenio colectivo)"
    for debut, nature in NATURES:
        if titre.startswith(debut):
            return nature
    return "Autre"


def _region(departement: str) -> str | None:
    d = departement.upper()
    if d.startswith(("COMUNIDAD", "COMUNITAT", "PRINCIPADO", "REGIÓN", "ILLES", "CIUDAD AUTÓNOMA", "JUNTA",
                     "GENERALITAT", "XUNTA", "GOBIERNO DE", "DIPUTACIÓN FORAL")) or "AUTÓNOMA" in d:
        nom = re.sub(r"^(COMUNIDAD AUTÓNOMA|COMUNITAT AUTÒNOMA|COMUNIDAD FORAL|COMUNIDAD|COMUNITAT|PRINCIPADO|"
                     r"REGIÓN|CIUDAD AUTÓNOMA)\s+(DE\s+|DEL\s+|D')?", "", d).strip()
        return nom.title() or departement.title()
    return None


def analyser_sommaire(donnees: dict, date: dt.date) -> list[TexteES]:
    textes = []
    for diario in _liste(((donnees.get("data") or {}).get("sumario") or {}).get("diario")):
        for sec in _liste(diario.get("seccion")):
            code = str(sec.get("codigo", ""))
            if code not in ("1", "3"):
                continue
            for dep in _liste(sec.get("departamento")):
                nom_dep = dep.get("nombre", "")
                blocs = []
                for ep in _liste(dep.get("epigrafe")) + _liste((dep.get("texto") or {}).get("epigrafe")):
                    blocs.append((ep.get("nombre", ""), _liste(ep.get("item"))))
                blocs.append(("", _liste(dep.get("item")) + _liste((dep.get("texto") or {}).get("item"))))
                for nom_ep, items in blocs:
                    convention = "convenios colectivos" in nom_ep.lower()
                    if code == "3" and not convention:
                        continue                      # section III : seules les conventions collectives
                    for it in items:
                        ident, titre = it.get("identificador"), " ".join((it.get("titulo") or "").split())
                        if not ident or not titre:
                            continue
                        region = _region(nom_dep)
                        nature = nature_depuis_titre(titre, convention)
                        if region and nature != "Autre":
                            nature = f"{nature} — {region}"
                        textes.append(TexteES(ident=ident, titre=titre, nature=nature, date_publication=date,
                                              lien=HTML.format(ident=ident), region=region))
    return textes


def derniers_textes(aujourd_hui: dt.date | None = None) -> list[TexteES]:
    aujourd_hui = aujourd_hui or dt.date.today()
    tous, vus = [], set()
    for i in range(JOURS):
        jour = aujourd_hui - dt.timedelta(days=i)
        r = _get(SOMMAIRE.format(date=jour.strftime("%Y%m%d")))
        if r is None:
            continue
        try:
            lot = analyser_sommaire(r.json(), jour)
        except ValueError as e:
            raise ErreurBOE(f"sommaire du BOE illisible ({e}).")
        for t in lot:
            if t.ident not in vus:
                vus.add(t.ident)
                tous.append(t)
    return tous


def texte_complet(ident: str) -> dict:
    r = _get(XML.format(ident=ident), headers={**ENTETE, "Accept": "application/xml"})
    if r is None:
        raise ErreurBOE(f"{ident} introuvable.")
    try:
        racine = ET.fromstring(r.content)
    except ET.ParseError as e:
        raise ErreurBOE(f"{ident} : XML illisible ({e}).")
    texte_el = racine.find("texto")
    contenu = html_en_texte(ET.tostring(texte_el, encoding="unicode")) if texte_el is not None else ""
    vigueur = (racine.findtext("metadatos/fecha_vigencia") or "").strip()
    notice = ""
    if re.fullmatch(r"\d{8}", vigueur):
        notice = f"[Date d'entrée en vigueur indiquée par le BOE : {vigueur[:4]}-{vigueur[4:6]}-{vigueur[6:]}]"
    return {"titre": "", "contenu": contenu, "notice": notice, "nor": ""}


def date_vigueur_officielle(notice: str) -> str | None:
    m = re.search(r"indiquée par le BOE : (\d{4}-\d{2}-\d{2})", notice or "")
    return m[1] if m else None


def extrait_pour_ia(contenu: str, limite: int) -> str:
    if len(contenu) <= limite:
        return contenu
    fin = contenu[-2500:]
    return contenu[:max(0, limite - len(fin) - 10)] + "\n[…]\n" + fin
