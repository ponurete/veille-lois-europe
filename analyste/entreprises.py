"""
Exemples d'entreprises RÉELLES — zéro invention.

L'IA ne donne que des critères (code d'activité, tailles). Ce module interroge un registre
officiel et recopie TELS QUELS les noms renvoyés. Les réponses brutes sont conservées comme preuve,
et verifier_exemples() contrôle que chaque nom affiché figure bien dans ces réponses.

Sources :
  🇫🇷 API Recherche d'entreprises de l'État (gratuite, sans clé)
  Secours : Wikidata (entreprises réelles, surtout les grandes) — affiché « (source : Wikidata) »
"""

from __future__ import annotations

import re
import time

import requests

API_FR = "https://recherche-entreprises.api.gouv.fr/search"
FICHE_FR = "https://annuaire-entreprises.data.gouv.fr/entreprise/{siren}"
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
ENTETE = {"User-Agent": "VeilleLoisEurope/0.1 (projet personnel de veille reglementaire)"}
TIMEOUT = 30

# Tailles -> critères du registre français
TRANCHES_FR = {
    "micro": "00,01",            # 0 à 2 salariés
    "TPE": "01,02,03",           # 1 à 9 salariés
    "PME": "11,12,21,22,31",     # 10 à 249 salariés
}
CATEGORIES_FR = {"ETI": "ETI", "GE": "GE"}

# Codes « fourre-tout » ou publics : ils renverraient des exemples hors sujet -> pas de recherche
CODES_TROP_VAGUES = {"94.99Z", "99.00Z", "96.09Z", "82.99Z", "94.91Z", "94.92Z"}


def code_utilisable(code: str | None) -> bool:
    return bool(code) and code not in CODES_TROP_VAGUES and not code.startswith("84.")
WIKIDATA_PAYS = {
    "FR": "Q142", "DE": "Q183", "IT": "Q38", "ES": "Q29", "NL": "Q55", "BE": "Q31", "PL": "Q36", "AT": "Q40",
    "SE": "Q34", "DK": "Q35", "FI": "Q33", "IE": "Q27", "PT": "Q45", "LU": "Q32", "GR": "Q41", "CZ": "Q213",
    "SK": "Q214", "HU": "Q28", "RO": "Q218", "BG": "Q219", "HR": "Q224", "SI": "Q215", "EE": "Q191",
    "LV": "Q211", "LT": "Q37", "CY": "Q229", "MT": "Q233",
}
PAYS_UE = list(WIKIDATA_PAYS)


def exemples_ue(criteres: list[dict], tailles: list[str], maxi: int = 4) -> tuple[list[dict], list[dict]]:
    """Texte de l'UE : registre officiel français (le seul registre national gratuit consultable par secteur),
    complété par Wikidata pour les autres pays de l'UE. Le pays de chaque entreprise est précisé."""
    criteres = [{"code_naf": c.get("code_naf"), "mot": c.get("mot")} for c in criteres]   # pas de département
    # Texte européen : on montre d'abord de grandes entreprises (plus parlantes), puis des PME
    ex, bruts = exemples_france(criteres, ["GE", "ETI"], maxi=maxi)
    if len(ex) < 2:
        ex2, bruts2 = exemples_france(criteres, tailles or ["PME"], maxi=maxi)
        vus = {e["identifiant"] for e in ex}
        ex += [e for e in ex2 if e["identifiant"] not in vus]
        bruts += bruts2
    if ex:
        return ex[:maxi], bruts
    # Dernier recours : Wikidata, une seule entreprise par pays
    try:
        autres, bruts_wd = exemples_wikidata([p for p in PAYS_UE if p != "FR"],
                                             [c for c in criteres if code_utilisable(c.get("code_naf"))], maxi=10)
    except requests.RequestException:
        return [], bruts
    par_pays = {}
    for e in autres:
        par_pays.setdefault(e["pays"], e)
    return list(par_pays.values())[:maxi], bruts + bruts_wd


def _get(url, params, essais=3, delai=None, **kw):
    for i in range(essais):
        try:
            r = requests.get(url, params=params, timeout=delai or TIMEOUT, headers=ENTETE, **kw)
            if r.status_code == 429:
                time.sleep(2 * (i + 1))
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if i == essais - 1:
                raise
            time.sleep(2 * (i + 1))
    return None


# --- France : registre officiel ---------------------------------------------

def rechercher_fr(code_naf: str, *, tranches: str | None = None, categories: str | None = None,
                  mot: str | None = None, departements: str | None = None, nombre: int = 25) -> dict:
    params = {"activite_principale": code_naf, "etat_administratif": "A", "per_page": nombre}
    if mot:
        params["q"] = mot
    if departements:
        params["departement"] = departements
    if tranches:
        params["tranche_effectif_salarie"] = tranches
    if categories:
        params["categorie_entreprise"] = categories
    time.sleep(0.2)  # l'API autorise ~7 requêtes/seconde
    rep = _get(API_FR, params) or {}
    return {"source": "registre_fr", "requete": params, "reponse": rep}


def _exemples_depuis_fr(brut: dict, maxi: int) -> list[dict]:
    sortie = []
    for e in (brut.get("reponse") or {}).get("results", []) or []:
        siege = e.get("siege") or {}
        if e.get("etat_administratif") != "A" or siege.get("etat_administratif") not in (None, "A"):
            continue
        nom, siren = e.get("nom_complet"), e.get("siren")
        if not nom or not siren:
            continue
        # Uniquement des entreprises : on écarte administrations (7…), organismes sociaux (8…),
        # associations, syndicats et fondations (9…)
        # Entrepreneurs individuels (1…) aussi écartés : leur nom est celui d'une personne privée.
        if str(e.get("nature_juridique") or "")[:1] in ("1", "7", "8", "9"):
            continue
        ville = siege.get("libelle_commune") or ""
        if (brut.get("requete") or {}).get("departement"):
            # Filtre géographique : on affiche la ville de l'établissement situé dans la zone visée
            locaux = [m for m in e.get("matching_etablissements") or []
                      if m.get("etat_administratif") == "A" and m.get("libelle_commune")]
            if not locaux:
                continue
            ville = locaux[0]["libelle_commune"]
        sortie.append({
            "nom": nom,                                     # recopié tel quel
            "ville": ville,
            "pays": "France",
            "lien": FICHE_FR.format(siren=siren),
            "identifiant": siren,
            "source": "registre_fr",
        })
        if len(sortie) >= maxi:
            break
    return sortie


def exemples_france(criteres: list[dict], tailles: list[str], maxi: int = 4) -> tuple[list[dict], list[dict]]:
    """
    criteres : [{"code_naf": "88.91A", "mot": "creche" | None, "departements": "2A,2B" | None}, …]
               (code vérifié dans la nomenclature officielle ; mot et départements sont des filtres
               OBLIGATOIRES : on ne les abandonne jamais, quitte à n'avoir aucun exemple)
    tailles  : ["TPE", "PME", "GE"…] (fournies par l'IA)
    Renvoie (exemples affichés, réponses brutes).
    Mélange grandes entreprises et PME quand c'est possible.
    """
    criteres = [c for c in criteres if code_utilisable(c.get("code_naf"))]
    bruts, exemples, vus = [], [], set()
    petites = ",".join(sorted({x for t in tailles if t in TRANCHES_FR for x in TRANCHES_FR[t].split(",")}))
    grandes = ",".join(CATEGORIES_FR[t] for t in tailles if t in CATEGORIES_FR)
    if not petites and not grandes:     # tailles non précisées : on mélange
        petites, grandes = TRANCHES_FR["PME"], "GE,ETI"

    def ajouter(brut, combien):
        bruts.append(brut)
        for ex in _exemples_depuis_fr(brut, combien + 10):
            if ex["identifiant"] not in vus and combien > 0:
                vus.add(ex["identifiant"])
                exemples.append(ex)
                combien -= 1

    def filtres(c):
        return {"mot": c.get("mot") or None, "departements": c.get("departements") or None}

    for c in criteres:
        if len(exemples) >= maxi:
            break
        try:
            if grandes:
                ajouter(rechercher_fr(c["code_naf"], categories=grandes, **filtres(c)), 1)
            if petites:
                ajouter(rechercher_fr(c["code_naf"], tranches=petites, **filtres(c)), 1)
        except requests.RequestException:
            continue

    # Compléter avec le premier profil (mêmes filtres, toutes tailles) si on a peu d'exemples
    if criteres and len(exemples) < maxi:
        try:
            ajouter(rechercher_fr(criteres[0]["code_naf"], **filtres(criteres[0])), maxi - len(exemples))
        except requests.RequestException:
            pass

    # Wikidata ne sait filtrer ni par mot ni par département : secours seulement sans ces filtres
    if not exemples and criteres and not any(c.get("mot") or c.get("departements") for c in criteres):
        try:
            ex_wd, brut_wd = exemples_wikidata("FR", criteres, maxi)
            bruts.extend(brut_wd)
            exemples.extend(ex_wd)
        except requests.RequestException:
            pass
    return exemples[:maxi], bruts


# --- Pays sans registre officiel consultable par secteur : Wikidata --------------

def exemples_wikidata_pays(pays: str, nom_pays: str):
    """Fabrique la fonction d'exemples d'un pays sans registre utilisable (ex. Allemagne) : Wikidata seul,
    entreprises actives uniquement (preuve d'activité récente), « (source : Wikidata) » affiché."""
    def exemples(criteres: list[dict], tailles: list[str], maxi: int = 4) -> tuple[list[dict], list[dict]]:
        criteres = [c for c in criteres if code_utilisable(c.get("code_naf"))]
        try:
            ex, bruts = exemples_wikidata(pays, criteres, maxi=maxi)
        except requests.RequestException:
            return [], []
        for e in ex:
            e["pays"] = e.get("pays") or nom_pays
        return ex, bruts
    return exemples


# --- Royaume-Uni : Companies House (registre officiel, clé gratuite) ------------

API_CH = "https://api.company-information.service.gov.uk/advanced-search/companies"
FICHE_CH = "https://find-and-update.company-information.service.gov.uk/company/{numero}"
TYPES_SOCIETES_CH = {"ltd", "plc", "llp", "private-unlimited", "oversea-company", "limited-partnership"}


def codes_sic(code_naf: str) -> str:
    """Code SIC britannique (2007) = code NACE à 4 chiffres + 1 chiffre. On interroge les 10 variantes :
    56.10C -> 56100,56101,…,56109 (seules celles qui existent renvoient des sociétés)."""
    base = code_naf[:5].replace(".", "")
    return ",".join(f"{base}{i}" for i in range(10))


def rechercher_ch(code_naf: str, *, mot: str | None = None, type_societe: str | None = None, nombre: int = 30) -> dict:
    import os
    cle = os.getenv("COMPANIES_HOUSE_API_KEY", "").strip()
    params = {"sic_codes": codes_sic(code_naf), "company_status": "active", "size": nombre}
    if mot:
        params["company_name_includes"] = mot
    if type_societe:
        params["company_type"] = type_societe
    if not cle:
        return {"source": "companies_house", "requete": params, "reponse": {}}
    for essai in range(3):
        try:
            r = requests.get(API_CH, params=params, auth=(cle, ""), timeout=TIMEOUT, headers=ENTETE)
            if r.status_code == 429:
                time.sleep(5 * (essai + 1))
                continue
            if r.status_code == 404:          # aucune société
                return {"source": "companies_house", "requete": params, "reponse": {"items": []}}
            r.raise_for_status()
            return {"source": "companies_house", "requete": params, "reponse": r.json()}
        except requests.RequestException:
            time.sleep(3 * (essai + 1))
    return {"source": "companies_house", "requete": params, "reponse": {}}


def _exemples_depuis_ch(brut: dict, maxi: int) -> list[dict]:
    sortie = []
    for e in (brut.get("reponse") or {}).get("items", []) or []:
        nom, numero = e.get("company_name"), e.get("company_number")
        if not nom or not numero or e.get("company_status") != "active":
            continue
        if e.get("company_type") not in TYPES_SOCIETES_CH:
            continue
        if re.fullmatch(r"[A-Z]{0,2}\d+ (LIMITED|LTD\.?|PLC)", nom):   # sociétés sans nom (un simple numéro)
            continue
        adresse = e.get("registered_office_address") or {}
        sortie.append({"nom": nom, "ville": adresse.get("locality") or "", "pays": "Royaume-Uni",
                       "lien": FICHE_CH.format(numero=numero), "identifiant": numero, "source": "companies_house"})
        if len(sortie) >= maxi:
            break
    return sortie


def exemples_uk(criteres: list[dict], tailles: list[str], maxi: int = 4) -> tuple[list[dict], list[dict]]:
    """Companies House ne donne pas les effectifs : on mélange en prenant une société cotée (plc) quand
    il y en a, puis des sociétés privées (ltd). Le mot-clé éventuel est un filtre obligatoire."""
    criteres = [c for c in criteres if code_utilisable(c.get("code_naf"))]
    bruts, exemples, vus = [], [], set()

    def ajouter(brut, combien):
        bruts.append(brut)
        for ex in _exemples_depuis_ch(brut, combien + 10):
            if ex["identifiant"] not in vus and combien > 0:
                vus.add(ex["identifiant"])
                exemples.append(ex)
                combien -= 1

    for c in criteres:
        if len(exemples) >= maxi:
            break
        ajouter(rechercher_ch(c["code_naf"], mot=c.get("mot"), type_societe="plc"), 1)
        ajouter(rechercher_ch(c["code_naf"], mot=c.get("mot"), type_societe="ltd"), 1)
    if criteres and len(exemples) < maxi:
        ajouter(rechercher_ch(criteres[0]["code_naf"], mot=criteres[0].get("mot")), maxi - len(exemples))
    return exemples[:maxi], bruts


# --- Secours : Wikidata --------------------------------------------------------

REQUETE_WIKIDATA = """
SELECT DISTINCT ?ent ?entLabel ?villeLabel ?paysLabel WHERE {{
  VALUES ?pays {{ {pays} }}
  ?secteur wdt:P4496 "{nace}" .
  ?ent wdt:P452 ?secteur ; wdt:P17 ?pays .
  # Vérifications : active, pas dissoute ni absorbée
  FILTER NOT EXISTS {{ ?ent wdt:P576 ?dissolution }}
  FILTER NOT EXISTS {{ ?ent wdt:P1366 ?remplacee }}
  FILTER NOT EXISTS {{ ?ent wdt:P2770 ?raison }}
  # Preuve d'activité récente : effectif ou chiffre d'affaires déclaré en 2020 ou après
  {{ ?ent p:P1128/pq:P585 ?quand }} UNION {{ ?ent p:P2139/pq:P585 ?quand }}
  FILTER(YEAR(?quand) >= 2020)
  # Pas d'administrations ni d'organismes publics (agences, autorités, ministères…)
  FILTER NOT EXISTS {{ ?ent wdt:P31/wdt:P279? ?typePublic .
                      VALUES ?typePublic {{ wd:Q327333 wd:Q2659904 wd:Q192350 wd:Q1639780 wd:Q105062392
                                            wd:Q7210356 wd:Q484652 wd:Q245065 wd:Q1802419 }} }}
  OPTIONAL {{ ?ent wdt:P159 ?ville . OPTIONAL {{ ?ville wdt:P17 ?paysVille }} }}
  # Siège dans le pays recherché (évite une filiale étrangère rattachée à plusieurs pays)
  FILTER(!BOUND(?paysVille) || ?paysVille = ?pays)
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "fr,en". }}
}} LIMIT 10
"""


def exemples_wikidata(pays: str | list[str], criteres: list[dict], maxi: int = 4) -> tuple[list[dict], list[dict]]:
    """pays : un code (« FR ») ou une liste de codes (pays de l'UE)."""
    codes = [pays] if isinstance(pays, str) else list(pays)
    qids = " ".join(f"wd:{WIKIDATA_PAYS[c]}" for c in codes if c in WIKIDATA_PAYS)
    if not qids:
        return [], []
    exemples, bruts, vus = [], [], set()
    debut = time.time()
    for c in criteres:
        code = c.get("code_naf") or ""
        if len(code) < 5:
            continue
        # 56.10C -> on essaie 56.10, puis 56.1, puis 56 (codes NACE européens, du plus précis au plus large)
        lignes = []
        for nace in (code[:5], code[:4], code[:2]):
            requete = REQUETE_WIKIDATA.format(nace=nace, pays=qids)
            # Wikidata est parfois très lent : un seul essai de 25 s, et on abandonne le pays si ça traîne
            # (l'alerte affichera « Aucun exemple vérifié » plutôt que de bloquer l'exécution)
            if time.time() - debut > 60:
                return exemples, bruts
            rep = _get(WIKIDATA_SPARQL, {"query": requete, "format": "json"}, essais=1, delai=25)
            bruts.append({"source": "wikidata", "requete": {"nace": nace, "pays": codes}, "reponse": rep})
            lignes = _lignes_wikidata(rep)
            if lignes:
                break
        for b in lignes:
            qid = b["ent"]["value"].rsplit("/", 1)[-1]
            nom = b.get("entLabel", {}).get("value", "")
            if qid in vus or not nom or nom == qid:
                continue
            vus.add(qid)
            exemples.append({"nom": nom, "ville": b.get("villeLabel", {}).get("value", ""),
                             "pays": b.get("paysLabel", {}).get("value", ""), "lien": b["ent"]["value"],
                             "identifiant": qid, "source": "wikidata"})
            if len(exemples) >= maxi:
                return exemples, bruts
    return exemples, bruts


def _lignes_wikidata(rep) -> list[dict]:
    res = rep.get("results") if isinstance(rep, dict) else None
    lignes = res.get("bindings") if isinstance(res, dict) else None
    return [b for b in (lignes or []) if isinstance(b, dict) and "ent" in b]


# --- Contrôle anti-invention -------------------------------------------------

def noms_dans_reponses(bruts: list[dict]) -> set[tuple[str, str]]:
    """Tous les couples (identifiant, nom) réellement présents dans les réponses des bases."""
    trouves = set()
    for b in bruts:
        rep = b.get("reponse") or {}
        if b.get("source") == "registre_fr":
            for e in rep.get("results", []) or []:
                trouves.add((e.get("siren"), e.get("nom_complet")))
        elif b.get("source") == "companies_house":
            for e in rep.get("items", []) or []:
                trouves.add((e.get("company_number"), e.get("company_name")))
        elif b.get("source") == "wikidata":
            for x in _lignes_wikidata(rep):
                trouves.add((x["ent"]["value"].rsplit("/", 1)[-1], x.get("entLabel", {}).get("value")))
    return trouves


def alleger_bruts(bruts: list[dict]) -> list[dict]:
    """Version compacte des réponses des bases, conservée comme preuve : uniquement les champs
    nécessaires au contrôle anti-invention (identifiant + nom exact)."""
    sortie = []
    for b in bruts:
        rep = b.get("reponse") or {}
        if b.get("source") == "registre_fr":
            rep = {"results": [{"siren": e.get("siren"), "nom_complet": e.get("nom_complet")}
                               for e in rep.get("results", []) or []]}
        elif b.get("source") == "wikidata":
            rep = {"results": {"bindings": [{"ent": x["ent"], "entLabel": x.get("entLabel", {})}
                                            for x in _lignes_wikidata(rep)]}}
        elif b.get("source") == "companies_house":
            rep = {"items": [{"company_number": e.get("company_number"), "company_name": e.get("company_name")}
                             for e in rep.get("items", []) or []]}
        sortie.append({"source": b.get("source"), "requete": b.get("requete"), "reponse": rep})
    return sortie


def verifier_exemples(exemples: list[dict], bruts: list[dict]) -> list[str]:
    """Renvoie la liste des noms affichés qui NE figurent PAS dans les réponses (doit être vide)."""
    connus = noms_dans_reponses(bruts)
    return [e["nom"] for e in exemples if (e.get("identifiant"), e.get("nom")) not in connus]
