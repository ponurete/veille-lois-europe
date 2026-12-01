"""
Agent Analyste : analyse complète en JSON structuré, puis recherche d'exemples d'entreprises
RÉELLES dans les registres (l'IA ne fournit que des critères, jamais de nom).
"""

from __future__ import annotations

import datetime as dt
import re

from commun import charger_config

TAILLES = ("micro", "TPE", "PME", "ETI", "GE")
LIBELLES_TAILLES = {"micro": "micro-entreprises", "TPE": "TPE", "PME": "PME",
                    "ETI": "ETI", "GE": "grandes entreprises"}

SYSTEME_ANALYSE = """Tu es juriste et consultant en stratégie. Tu analyses un texte officiel {pays} pour des
entrepreneurs, en français simple, sans jargon. Le texte a été classé dans la catégorie « {categorie} ».

RÈGLE ABSOLUE : n'écris JAMAIS de nom d'entreprise, de marque ou de personne. Décris des profils
(ex. « boulangeries artisanales de moins de 10 salariés ») et donne des codes d'activité.

Réponds UNIQUEMENT avec un objet JSON ayant exactement ces clés :
{{
  "type_texte": "Loi | Décret | Arrêté | Ordonnance | Décision | …",
  "titre_court": "titre court et parlant, 90 caractères maximum",
  "en_bref": "la loi résumée en UNE phrase",
  "date_entree_vigueur": "AAAA-MM-JJ ou null si le texte ne précise rien",
  "deja_en_vigueur": true ou false,
  "echeances": [{{"date": "AAAA-MM-JJ", "description": "ce qui se passe à cette date"}}],
  "concerne": {{
    "tailles": ["micro" | "TPE" | "PME" | "ETI" | "GE"],
    "secteurs": ["secteur en clair", "..."],
    "clients": "pour la catégorie CLIENTS : quels clients sont touchés ; sinon null",
    "entreprises_indirectes": "pour la catégorie CLIENTS : quelles entreprises sont indirectement concernées ; sinon null"
  }},
  "visees": [{{"profil": "profil concret le plus touché", "code_naf": "NN.NNX", "libelle_naf": "libellé officiel"}}],
  "ce_qui_change": ["3 phrases maximum, langage simple"],
  "problemes": ["problèmes créés pour les entreprises : coûts, démarches, risques de sanction, compétences manquantes…"],
  "solutions": ["solutions concrètes"],
  "opportunite": {{"outil": "outil, logiciel ou service que les entreprises vont devoir trouver", "note": 0 à 10, "justification": "une phrase"}},
  "hashtags": ["choisis 2 à 5 hashtags UNIQUEMENT dans cette liste : {hashtags}"]
}}
Règles :
- "titre_court" : dit de quoi parle le texte (ex. « SMIC : +1,6 % au 1er décembre 2026 »), sans recopier
  « Arrêté du… » ni la date de signature (le type est affiché à part).
- Profils visés : uniquement des ENTREPRISES (jamais des patients, administrations ou associations),
  1 à 3 profils, du plus touché au moins touché. Si le texte touche toutes les entreprises (ex. SMIC),
  cite les secteurs où l'effet est le plus fort concrètement. Code de la nomenclature {nomenclature}
  (format NN.NNX, ex. 56.10C). Il sera vérifié dans la liste officielle.
- Hashtags : uniquement ceux qui décrivent directement le texte (secteur touché + thème), 2 à 4.
- Ne remplis "echeances" qu'avec des dates futures DIFFÉRENTES de l'entrée en vigueur (période transitoire,
  date limite de mise en conformité…). Sinon, liste vide.
- Ne cite que des chiffres, montants et dates présents dans le texte.
- Dates : uniquement celles écrites dans le texte (« Entrée en vigueur » de la notice, articles). Ne les invente pas.
  Si le texte ne dit rien, mets null (on appliquera la règle par défaut).
- La note d'opportunité mesure le besoin d'un nouvel outil créé par ce texte (0 = aucun, 10 = besoin massif et urgent).
- Écris en français, même si le texte est dans une autre langue."""


def systeme_analyse(categorie: str, pays: str = "français", nomenclature: str = "NAF rév. 2 (France)",
                    consigne: str = "") -> str:
    h = charger_config("hashtags.json")
    texte = SYSTEME_ANALYSE.format(pays=pays, categorie=categorie, nomenclature=nomenclature,
                                   hashtags=" ".join(h["secteurs"] + h["themes"]))
    return texte + ("\n" + consigne if consigne else "")


def message_analyse(titre: str, nature: str, date_publication: str, notice: str, contenu: str,
                    limite: int) -> str:
    corps = (f"Type : {nature}\nTitre : {titre}\nDate de publication au journal officiel : {date_publication}\n")
    if notice:
        corps += f"\nNotice officielle :\n{notice}\n"
    corps += f"\nTexte :\n{contenu}\n"
    return corps[:limite]


# --- Contrôle et nettoyage de la réponse de l'IA -----------------------------

_RE_NAF = re.compile(r"^\d{2}\.\d{2}[A-Z]$")
_RE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _date(v) -> str | None:
    if isinstance(v, str) and _RE_DATE.match(v.strip()):
        try:
            dt.date.fromisoformat(v.strip())
            return v.strip()
        except ValueError:
            return None
    return None


def _liste_txt(v, maxi: int) -> list[str]:
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list):
        return []
    return [str(x).strip() for x in v if str(x).strip()][:maxi]


_REGLES_RELATIVES = [
    (re.compile(r"vingtième jour suivant (celui de )?sa publication", re.I), 20, "20 jours après la publication"),
    (re.compile(r"(le )?jour suivant (celui de )?sa publication|lendemain de sa publication", re.I), 1,
     "lendemain de la publication"),
    (re.compile(r"(le )?jour de sa publication", re.I), 0, "jour de la publication"),
    # Espagnol : « entrará en vigor el día siguiente al de su publicación », « a los veinte días »
    (re.compile(r"entrar[áa] en vigor (a los|transcurridos) veinte días", re.I), 20, "20 jours après la publication"),
    (re.compile(r"entrar[áa] en vigor el mismo día de su publicación", re.I), 0, "jour de la publication"),
    (re.compile(r"entrar[áa] en vigor el día siguiente al de su publicación", re.I), 1, "lendemain de la publication"),
    # Allemand : « tritt am Tag nach der Verkündung in Kraft »
    (re.compile(r"am tag nach (der|ihrer|seiner) verkündung in kraft", re.I), 1, "lendemain de la publication"),
    (re.compile(r"mit dem tag (der|ihrer|seiner) verkündung in kraft|am tag (der|ihrer|seiner) verkündung in kraft",
                re.I), 0, "jour de la publication"),
]
_PREMIER_DU_MOIS_SUIVANT = re.compile(
    r"am ersten tag des (auf die|der) verkündung folgenden (kalender)?monats in kraft", re.I)


def date_relative(contenu: str, date_publication: str) -> tuple[str, str] | None:
    """Lit dans le texte une entrée en vigueur exprimée par rapport à la publication
    (ex. « le vingtième jour suivant celui de sa publication », « am Tag nach der Verkündung »)."""
    pub = dt.date.fromisoformat(date_publication)
    if _PREMIER_DU_MOIS_SUIVANT.search(contenu or ""):
        suivant = (pub.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        return suivant.isoformat(), "1er jour du mois suivant la publication"
    for motif, jours, libelle in _REGLES_RELATIVES:
        if motif.search(contenu or ""):
            return (pub + dt.timedelta(days=jours)).isoformat(), libelle
    return None


def nettoyer_analyse(brut: dict, date_publication: str, *, contenu: str = "", delai_defaut: int = 1,
                     libelle_defaut: str = "lendemain de la publication") -> dict:
    """Vérifie et corrige la réponse de l'IA. Les calculs (dates par défaut, pastille) sont faits ici,
    par le programme, pas par l'IA.
    delai_defaut / libelle_defaut : règle légale du territoire quand le texte ne dit rien
    (France : lendemain de la publication ; UE : 20e jour suivant la publication)."""
    h = charger_config("hashtags.json")
    autorises = {x.lower(): x for x in h["secteurs"] + h["themes"]}

    concerne = brut.get("concerne") if isinstance(brut.get("concerne"), dict) else {}
    tailles = [t for t in TAILLES if t.lower() in {str(x).lower() for x in concerne.get("tailles", []) or []}]

    visees = []
    for v in brut.get("visees", []) or []:
        if not isinstance(v, dict):
            continue
        code = str(v.get("code_naf", "")).strip().upper().replace(" ", "")
        if re.match(r"^\d{4}[A-Z]$", code):          # 5610C -> 56.10C
            code = f"{code[:2]}.{code[2:]}"
        visees.append({
            "profil": str(v.get("profil", "")).strip(),
            "code_naf": code if _RE_NAF.match(code) else None,
            "libelle_naf": str(v.get("libelle_naf", "")).strip(),
        })
    visees = [v for v in visees if v["profil"]][:3]

    opp = brut.get("opportunite") if isinstance(brut.get("opportunite"), dict) else {}
    try:
        note = max(0, min(10, int(round(float(opp.get("note", 0))))))
    except (TypeError, ValueError):
        note = 0

    hashtags = []
    for x in brut.get("hashtags", []) or []:
        x = str(x).strip()
        x = x if x.startswith("#") else "#" + x
        if x.lower() in autorises and autorises[x.lower()] not in hashtags:
            hashtags.append(autorises[x.lower()])

    date_ev = _date(brut.get("date_entree_vigueur"))
    date_estimee, regle = False, None
    if not date_ev:
        relative = date_relative(contenu, date_publication)
        if relative:                       # date écrite dans le texte, calculée par le programme
            date_ev, regle = relative
        else:                              # le texte ne dit rien : règle légale du territoire
            date_ev = (dt.date.fromisoformat(date_publication) + dt.timedelta(days=delai_defaut)).isoformat()
            date_estimee, regle = True, libelle_defaut

    echeances = []
    for e in brut.get("echeances", []) or []:
        if (isinstance(e, dict) and _date(e.get("date")) and str(e.get("description", "")).strip()
                and _date(e["date"]) > date_publication            # pas « publication au JO » ni passé
                and not re.search(r"publication", str(e["description"]), re.I)):
            echeances.append({"date": _date(e["date"]), "description": str(e["description"]).strip()})

    # Si une partie du texte s'applique AVANT la date annoncée, c'est la première date qui compte
    # (pastille d'urgence et rappels).
    if not date_estimee and echeances and echeances[0]["date"] < date_ev:
        echeances.append({"date": date_ev, "description": "entrée en vigueur du reste du texte"})
        date_ev = echeances[0]["date"]
        echeances = sorted(echeances, key=lambda e: e["date"])
    echeances = [e for e in echeances if e["date"] != date_ev]   # doublon de l'entrée en vigueur

    return {
        "type_texte": str(brut.get("type_texte") or "").strip() or "Texte",
        "titre_court": str(brut.get("titre_court") or "").strip()[:120],
        "en_bref": str(brut.get("en_bref") or "").strip(),
        "date_entree_vigueur": date_ev,
        "date_estimee": date_estimee,
        "regle_date": regle,
        "deja_en_vigueur": bool(brut.get("deja_en_vigueur")),
        "echeances": sorted(echeances, key=lambda e: e["date"])[:6],
        "concerne": {
            "tailles": tailles,
            "secteurs": _liste_txt(concerne.get("secteurs"), 6),
            "clients": (str(concerne.get("clients")).strip() if concerne.get("clients") else None),
            "entreprises_indirectes": (str(concerne.get("entreprises_indirectes")).strip()
                                       if concerne.get("entreprises_indirectes") else None),
        },
        "visees": visees,
        "ce_qui_change": _liste_txt(brut.get("ce_qui_change"), 3),
        "problemes": _liste_txt(brut.get("problemes"), 5),
        "solutions": _liste_txt(brut.get("solutions"), 5),
        "opportunite": {
            "outil": str(opp.get("outil") or "").strip(),
            "note": note,
            "justification": str(opp.get("justification") or "").strip(),
        },
        "hashtags": hashtags[:5],
    }


def _nombres(texte: str) -> set[str]:
    t = (texte or "").replace(" ", " ").replace("\xa0", " ")
    t = re.sub(r"(?<=\d)[ .](?=\d{3}\b)", "", t)          # 1 897,35 ou 1.897,35 -> 1897,35
    sortie = set()
    for n in re.findall(r"\d+(?:,\d+)?", t):
        n = n.replace(",", ".")
        if "." in n:
            n = n.rstrip("0").rstrip(".")
        sortie.add(n.lstrip("0") or "0")
    return sortie


def _nombres_anglais(texte: str) -> set[str]:
    """Convention anglaise : « 1,000.50 » = mille virgule cinquante."""
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", texte or "")
    sortie = set()
    for n in re.findall(r"\d+(?:\.\d+)?", t):
        if "." in n:
            n = n.rstrip("0").rstrip(".")
        sortie.add(n.lstrip("0") or "0")
    return sortie


def chiffres_inconnus(phrase: str, source: str) -> set[str]:
    """Chiffres de la phrase (en français) absents du texte officiel, quelle que soit sa langue (doit être vide)."""
    return _nombres(phrase) - (_nombres(source) | _nombres_anglais(source))


def controler_chiffres(analyse: dict, source: str) -> tuple[dict, list[str]]:
    """Supprime toute phrase contenant un chiffre absent du texte officiel.
    Renvoie (analyse corrigée, liste des problèmes bloquants sur le titre ou le résumé)."""
    bloquants = [f"{c} : {sorted(chiffres_inconnus(analyse[c], source))}"
                 for c in ("titre_court", "en_bref") if chiffres_inconnus(analyse[c], source)]
    corrige = dict(analyse)
    for champ in ("ce_qui_change", "problemes", "solutions"):
        corrige[champ] = [p for p in analyse[champ] if not chiffres_inconnus(p, source)]
    o = dict(analyse["opportunite"])
    if chiffres_inconnus(o["outil"] + " " + o["justification"], source):
        o["justification"] = ""
    corrige["opportunite"] = o
    return corrige, bloquants


def pastille(date_entree_vigueur: str, aujourd_hui: dt.date | None = None) -> str:
    """🔴 < 3 mois (ou déjà en vigueur), 🟠 3 à 12 mois, 🟢 > 12 mois."""
    aujourd_hui = aujourd_hui or dt.date.today()
    jours = (dt.date.fromisoformat(date_entree_vigueur) - aujourd_hui).days
    if jours < 91:
        return "🔴"
    if jours <= 365:
        return "🟠"
    return "🟢"
