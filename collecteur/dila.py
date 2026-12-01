"""
Source de SECOURS pour la France : données ouvertes officielles du Journal officiel publiées par la DILA
(https://echanges.dila.gouv.fr/OPENDATA/JORF/), gratuites et sans identifiant.

Utilisée automatiquement quand l'API Légifrance (PISTE) refuse la connexion, ce qui arrive par moments
depuis les serveurs de GitHub. Une archive (.tar.gz) est publiée à chaque parution du JO ; elle contient,
pour chaque texte, son titre, sa nature, sa date, sa notice et le texte de ses articles.
"""

from __future__ import annotations

import datetime as dt
import io
import re
import tarfile
import time
import xml.etree.ElementTree as ET

import requests

from collecteur.france import deviner_nature, html_en_texte, lien_officiel

INDEX = "https://echanges.dila.gouv.fr/OPENDATA/JORF/"
ENTETE = {"User-Agent": "VeilleLoisEurope/0.1 (projet personnel de veille reglementaire)"}
TIMEOUT = 120


class ErreurDILA(Exception):
    pass


def _get(url: str) -> requests.Response:
    derniere = ""
    for essai in range(1, 4):
        try:
            r = requests.get(url, headers=ENTETE, timeout=TIMEOUT)
            if r.status_code == 200:
                return r
            derniere = str(r.status_code)
        except requests.RequestException as e:
            derniere = e.__class__.__name__
        time.sleep(4 * essai)
    raise ErreurDILA(f"{url} ne répond pas ({derniere}).")


def archives_recentes(jours: int = 3, aujourd_hui: dt.date | None = None) -> list[str]:
    aujourd_hui = aujourd_hui or dt.date.today()
    noms = sorted(set(re.findall(r'href="(JORF_(\d{8})-\d{6}\.tar\.gz)"', _get(INDEX).text)))
    limite = aujourd_hui - dt.timedelta(days=jours)
    return [INDEX + n for n, d in noms if dt.datetime.strptime(d, "%Y%m%d").date() >= limite]


def _texte(el) -> str:
    """Contenu HTML d'un élément <CONTENU> -> texte brut."""
    if el is None:
        return ""
    return html_en_texte(ET.tostring(el, encoding="unicode", method="xml"))


def lire_archive(contenu_targz: bytes) -> dict[str, dict]:
    """Renvoie {JORFTEXT…: {titre, nature, date_publication, notice, contenu, nor, lien}}."""
    textes: dict[str, dict] = {}
    articles: dict[str, list[tuple[str, str]]] = {}
    with tarfile.open(fileobj=io.BytesIO(contenu_targz), mode="r:gz") as tf:
        for m in tf.getmembers():
            if not m.isfile() or not m.name.endswith(".xml"):
                continue
            if "/texte/version/" in m.name:
                x = ET.fromstring(tf.extractfile(m).read())
                ident = x.findtext("./META/META_COMMUN/ID") or ""
                titre = " ".join((x.findtext(".//META_TEXTE_VERSION/TITREFULL") or "").split())
                date = x.findtext(".//META_TEXTE_CHRONICLE/DATE_PUBLI") or ""
                if not ident.startswith("JORFTEXT") or not titre or not date:
                    continue
                textes[ident] = {
                    "titre": titre, "nature": deviner_nature(titre),
                    "date_publication": dt.date.fromisoformat(date),
                    "notice": _texte(x.find("./NOTICE/CONTENU")),
                    "nor": x.findtext(".//META_TEXTE_CHRONICLE/NOR") or "",
                    "lien": lien_officiel(ident),
                }
            elif "/article/" in m.name:
                x = ET.fromstring(tf.extractfile(m).read())
                parent = x.find("./CONTEXTE/TEXTE")
                if parent is None:
                    continue
                num = x.findtext(".//META_ARTICLE/NUM") or ""
                corps = _texte(x.find("./BLOC_TEXTUEL/CONTENU"))
                if corps:
                    articles.setdefault(parent.get("cid"), []).append((num, corps))
    for ident, t in textes.items():
        t["contenu"] = "\n".join((f"Article {n} : " if n else "") + c for n, c in articles.get(ident, []))
    return textes


class SecoursDILA:
    """Lit (une seule fois par exécution) les archives récentes et les garde en mémoire."""

    def __init__(self, jours: int = 3):
        self.jours = jours
        self._textes: dict[str, dict] | None = None

    def textes(self, aujourd_hui: dt.date | None = None) -> dict[str, dict]:
        if self._textes is None:
            aujourd_hui = aujourd_hui or dt.date.today()
            limite = aujourd_hui - dt.timedelta(days=self.jours + 1)
            self._textes = {}
            for url in archives_recentes(self.jours, aujourd_hui):
                try:
                    lot = lire_archive(_get(url).content)
                except (tarfile.TarError, ET.ParseError) as e:
                    raise ErreurDILA(f"archive illisible {url} ({e.__class__.__name__}).")
                # Les archives contiennent aussi d'anciens textes remis à jour : seuls les textes
                # PUBLIÉS récemment au JO sont des nouveautés
                self._textes.update({i: t for i, t in lot.items() if t["date_publication"] >= limite})
        return self._textes
