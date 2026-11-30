"""
Agent Collecteur — France (JORF, via l'API Légifrance de la DILA sur le portail PISTE).

Étapes :
  1. obtenir un « jeton d'accès » (un laissez-passer valable ~1 h) avec client_id / client_secret ;
  2. demander la liste des derniers Journaux officiels (/consult/lastNJo) ;
  3. ouvrir le sommaire du JO voulu (/consult/jorfCont) et en extraire les textes.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import time
from dataclasses import dataclass

import requests

URLS = {
    "production": {
        "token": "https://oauth.piste.gouv.fr/api/oauth/token",
        "api": "https://api.piste.gouv.fr/dila/legifrance/lf-engine-app",
    },
    "sandbox": {
        "token": "https://sandbox-oauth.piste.gouv.fr/api/oauth/token",
        "api": "https://sandbox-api.piste.gouv.fr/dila/legifrance/lf-engine-app",
    },
}

TIMEOUT = 30
ESSAIS = 3


class ErreurLegifrance(Exception):
    """Erreur expliquée en français, affichée telle quelle à l'utilisateur."""


@dataclass
class Texte:
    id: str            # identifiant Légifrance, ex. JORFTEXT000050000000
    titre: str
    nature: str        # Décret, Arrêté, Loi… (déduit du titre)
    date_publication: dt.date
    lien: str


@dataclass
class NumeroJO:
    id: str            # identifiant du numéro, ex. JORFCONT000050000000
    titre: str
    date_publication: dt.date


NATURES = [
    "Loi organique", "Loi", "Ordonnance", "Décret", "Arrêté", "Décision",
    "Délibération", "Avis", "Circulaire", "Instruction", "Rectificatif",
    "Résolution", "Convention", "Accord", "Avenant", "Proclamation", "Rapport",
    "Liste", "Information", "Communiqué", "Vocabulaire",
]


def deviner_nature(titre: str) -> str:
    t = titre.strip()
    for n in NATURES:  # "Loi organique" testé avant "Loi"
        if t.lower().startswith(n.lower()):
            return n
    return "Autre"


def lien_officiel(texte_id: str) -> str:
    return f"https://www.legifrance.gouv.fr/jorf/id/{texte_id}"


def _date_depuis_ms(valeur) -> dt.date | None:
    """L'API donne les dates en millisecondes depuis 1970 (ou parfois en texte AAAA-MM-JJ)."""
    if valeur is None:
        return None
    if isinstance(valeur, (int, float)):
        return dt.datetime.fromtimestamp(valeur / 1000, tz=dt.timezone.utc).astimezone().date()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(valeur))
    if m:
        return dt.date(int(m[1]), int(m[2]), int(m[3]))
    return None


class ClientLegifrance:
    def __init__(self, client_id: str | None = None, client_secret: str | None = None,
                 environnement: str | None = None):
        self.client_id = client_id or os.getenv("PISTE_CLIENT_ID", "")
        self.client_secret = client_secret or os.getenv("PISTE_CLIENT_SECRET", "")
        self.env = (environnement or os.getenv("PISTE_ENV", "production")).strip().lower()
        if self.env not in URLS:
            raise ErreurLegifrance(
                f"PISTE_ENV vaut « {self.env} » : il faut « production » ou « sandbox »."
            )
        if not self.client_id or not self.client_secret:
            raise ErreurLegifrance(
                "Identifiants PISTE manquants. Ouvrez le fichier .env et remplissez "
                "PISTE_CLIENT_ID et PISTE_CLIENT_SECRET (voir le guide)."
            )
        self._jeton: str | None = None
        self._jeton_expire = 0.0

    # --- Jeton d'accès -------------------------------------------------------
    def _obtenir_jeton(self) -> str:
        if self._jeton and time.time() < self._jeton_expire - 60:
            return self._jeton
        # PISTE refuse parfois brièvement des identifiants valides (panne passagère) : on réessaie
        for essai in range(1, 4):
            try:
                return self._demander_jeton()
            except ErreurLegifrance:
                if essai == 3:
                    raise
                time.sleep(20 * essai)

    def _demander_jeton(self) -> str:
        try:
            r = requests.post(
                URLS[self.env]["token"],
                data={
                    "grant_type": "client_credentials",
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "scope": "openid",
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=TIMEOUT,
            )
        except requests.RequestException as e:
            raise ErreurLegifrance(f"Impossible de joindre PISTE ({e.__class__.__name__}). Connexion internet ?")
        if r.status_code in (400, 401):
            raise ErreurLegifrance(
                "PISTE refuse les identifiants (client_id / client_secret incorrects, "
                f"ou mauvais environnement : vous êtes en « {self.env} »)."
            )
        if not r.ok:
            raise ErreurLegifrance(f"PISTE a répondu une erreur {r.status_code} lors de la connexion.")
        donnees = r.json()
        self._jeton = donnees["access_token"]
        self._jeton_expire = time.time() + int(donnees.get("expires_in", 3600))
        return self._jeton

    # --- Appel générique à l'API -------------------------------------------
    def appeler(self, chemin: str, corps: dict) -> dict:
        url = URLS[self.env]["api"] + chemin
        derniere_erreur = ""
        for essai in range(1, ESSAIS + 1):
            try:
                r = requests.post(
                    url, json=corps, timeout=TIMEOUT,
                    headers={
                        "Authorization": f"Bearer {self._obtenir_jeton()}",
                        "Accept": "application/json",
                        "Content-Type": "application/json",
                    },
                )
            except requests.RequestException as e:
                derniere_erreur = e.__class__.__name__
                time.sleep(2 * essai)
                continue
            if r.status_code == 401:          # jeton expiré : on en redemande un
                self._jeton = None
                derniere_erreur = "401"
                continue
            if r.status_code == 403:
                raise ErreurLegifrance(
                    "Accès refusé (403) : dans PISTE, vérifiez que votre application est bien "
                    "abonnée à l'API Légifrance et que les conditions d'utilisation ont été acceptées."
                )
            if r.status_code == 429 or r.status_code >= 500:
                derniere_erreur = str(r.status_code)
                time.sleep(3 * essai)
                continue
            if not r.ok:
                raise ErreurLegifrance(f"Légifrance a répondu une erreur {r.status_code} sur {chemin}.")
            return r.json()
        raise ErreurLegifrance(f"Légifrance ne répond pas sur {chemin} après {ESSAIS} essais ({derniere_erreur}).")

    # --- Fonctions métier ---------------------------------------------------
    def derniers_numeros(self, combien: int = 10) -> list[NumeroJO]:
        donnees = self.appeler("/consult/lastNJo", {"nbElement": combien})
        return analyser_derniers_numeros(donnees)

    def textes_du_numero(self, numero: NumeroJO) -> list[Texte]:
        donnees = self.appeler("/consult/jorfCont", {"id": numero.id})
        return analyser_sommaire(donnees, numero.date_publication)

    def texte_complet(self, texte_id: str) -> dict:
        """Contenu d'un texte : notice officielle, articles, NOR, nature."""
        return analyser_texte_complet(self.appeler("/consult/jorf", {"textCid": texte_id}))


# --- Lecture des réponses (séparée pour pouvoir la tester sans internet) ----

def analyser_derniers_numeros(donnees: dict) -> list[NumeroJO]:
    numeros = []
    for c in donnees.get("containers", []) or []:
        date = _date_depuis_ms(c.get("datePubli"))
        if c.get("id") and date:
            numeros.append(NumeroJO(id=c["id"], titre=c.get("titre", ""), date_publication=date))
    numeros.sort(key=lambda n: n.date_publication, reverse=True)
    return numeros


def analyser_sommaire(donnees, date_publication: dt.date) -> list[Texte]:
    """Parcourt tout l'arbre du sommaire et garde chaque texte (id commençant par JORFTEXT)."""
    vus: set[str] = set()
    textes: list[Texte] = []

    def parcourir(noeud):
        if isinstance(noeud, dict):
            ident = noeud.get("id")
            if isinstance(ident, str) and ident.startswith("JORFTEXT") and ident not in vus:
                titre = (noeud.get("titre") or noeud.get("title") or "").strip()
                if titre:
                    vus.add(ident)
                    textes.append(Texte(
                        id=ident, titre=titre, nature=deviner_nature(titre),
                        date_publication=date_publication, lien=lien_officiel(ident),
                    ))
            for v in noeud.values():
                parcourir(v)
        elif isinstance(noeud, list):
            for v in noeud:
                parcourir(v)

    parcourir(donnees)
    return textes


def html_en_texte(html: str | None) -> str:
    """Retire les balises HTML et garde un texte lisible."""
    if not html:
        return ""
    t = re.sub(r"<br\s*/?>|</p>|</li>|</tr>", "\n", html, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    for a, b in (("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"),
                 ("&quot;", '"'), ("&#39;", "'"), ("&apos;", "'")):
        t = t.replace(a, b)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n", t)
    return t.strip()


def analyser_texte_complet(d: dict) -> dict:
    articles = []

    def parcourir_sections(noeud):
        for a in noeud.get("articles", []) or []:
            contenu = html_en_texte(a.get("content"))
            if contenu:
                num = a.get("num") or ""
                articles.append((f"Article {num} : " if num else "") + contenu)
        for s in noeud.get("sections", []) or []:
            if s.get("title"):
                articles.append(f"[{html_en_texte(s['title'])}]")
            parcourir_sections(s)

    parcourir_sections(d)
    return {
        "nature_api": d.get("nature") or "",
        "nor": d.get("nor") or "",
        "notice": html_en_texte(d.get("notice")),
        "visa": html_en_texte(d.get("visa")),
        "contenu": "\n".join(articles),
        "date_texte": _date_depuis_ms(d.get("dateTexte")),
        "rectificatif": d.get("rectificatif"),
    }


def choisir_numero(numeros: list[NumeroJO], jour: dt.date) -> NumeroJO | None:
    """Le JO du jour demandé ; à défaut (pas de JO ce jour-là), None."""
    for n in numeros:
        if n.date_publication == jour:
            return n
    return None
