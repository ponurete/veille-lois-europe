"""
Relecture de l'analyse par une seconde IA, avec les données officielles sous les yeux :
  - codes d'activité : choisis UNIQUEMENT dans la liste officielle INSEE fournie ;
  - hashtags : on retire ceux qui ne correspondent pas au texte (jamais d'ajout hors liste fixe) ;
  - dernier contrôle : le texte crée-t-il vraiment une règle utile pour des entreprises ?
"""

from __future__ import annotations

import re

from commun import naf

SYSTEME_RELECTURE = """Tu es un relecteur exigeant d'une veille réglementaire destinée à des entrepreneurs.
On te donne un texte officiel, l'analyse rédigée par un collègue, et pour chaque profil d'entreprises visé
une liste de codes d'activité OFFICIELS avec leur libellé exact. Ces codes suivent la nomenclature européenne
NACE (commune à tous les pays d'Europe, y compris le Royaume-Uni), détaillée selon sa déclinaison française NAF :
ils servent pour TOUS les territoires, leur forme française ne signifie pas que le texte concerne la France.

Ta mission :
1. Pour chaque profil, choisis dans SA liste le code dont le libellé officiel correspond le mieux à
   l'activité réelle de ces entreprises. Si aucun code de la liste ne correspond vraiment, ou si le profil
   ne décrit pas des entreprises (patients, administrations, associations, particuliers…), mets null.
   N'invente jamais de code : uniquement un code présent dans la liste du profil. Lis bien le libellé :
   « Enseignement de la conduite » = auto-écoles, pas la navigation ; « Activités juridiques » regroupe
   avocats ET notaires ; etc.
   Ensuite, pour que les exemples d'entreprises soient vraiment pertinents :
   - "mot" : si le libellé officiel est plus large que le profil (ex. notaires dans « Activités juridiques »,
     pharmacies dans « Commerce de détail de produits pharmaceutiques »), donne UN mot qui figure presque
     toujours dans le nom de ces entreprises (ex. "notaire", "pharmacie", "boulangerie") ; sinon null.
   - "departements" : si le texte ne concerne qu'un territoire précis (AOP d'une région, outre-mer, une
     zone), liste les codes de département concernés (ex. ["2A","2B"], ["10"], ["973"]) ; sinon null.
2. Parmi les hashtags proposés, garde uniquement ceux qui correspondent DIRECTEMENT au contenu du texte.
3. Vérifie que le texte impose, modifie ou ouvre quelque chose de concret pour des entreprises
   (ou pour leurs clients, si la catégorie est CLIENTS). Si l'impact sur les entreprises est nul ou
   anecdotique, mets "utile": false. Sont anecdotiques : organisation interne d'un ordre professionnel
   sans effet sur l'activité, mesure symbolique, texte purement administratif, simple correction
   rédactionnelle (suppression d'une mention, d'une date, renumérotation), liste nominative
   d'établissements, mesure de quelques jours, diplôme ou formation sans obligation pour les employeurs.
   Le lecteur veut UNIQUEMENT les textes qui changent concrètement quelque chose pour des entreprises.

4. Choisis la RUBRIQUE (secteur) où ranger l'alerte : UNE seule clé de la liste « Rubriques possibles »,
   celle du secteur le plus concerné. Une règle qui touche toutes les entreprises sur un thème précis va dans
   la rubrique de ce thème (ex. SMIC -> emploi ; TVA -> fiscalite) ; « general » seulement si aucune ne convient.

Réponds UNIQUEMENT en JSON :
{"profils": [{"numero": 1, "code_naf": "NN.NNX" ou null, "mot": "..." ou null, "departements": [...] ou null}],
 "hashtags": ["#..."], "rubrique": "cle",
 "utile": true ou false, "raison": "une phrase"}"""


def message_relecture(titre: str, categorie: str, analyse: dict, notice: str,
                      territoire: str = "France") -> tuple[str, list[list[str]]]:
    """Construit le message et renvoie aussi, pour chaque profil, la liste des codes autorisés."""
    lignes = [f"Territoire suivi : {territoire}. Le lecteur suit ce territoire en particulier : juge l'utilité "
              f"pour les entreprises DE CE TERRITOIRE (un texte qui ne s'applique qu'à une partie du territoire, "
              f"par exemple une région, reste utile s'il change quelque chose pour les entreprises de cette partie).",
              f"Titre : {titre}", f"Catégorie : {categorie}",
              f"En bref : {analyse['en_bref']}", "Ce qui change : " + " ".join(analyse["ce_qui_change"])]
    if notice:
        lignes.append(f"Notice officielle : {notice[:1200]}")
    lignes.append("Hashtags proposés : " + " ".join(analyse["hashtags"]))
    from commun import secteurs
    lignes.append("Rubriques possibles :\n" + secteurs.liste_pour_ia())
    autorises = []
    for i, v in enumerate(analyse["visees"], 1):
        cands = naf.candidats(v.get("code_naf"), v["profil"])
        autorises.append([c for c, _ in cands])
        lignes.append(f"\nProfil {i} : {v['profil']}")
        lignes.append("Codes possibles :")
        lignes.extend(f"  {c} : {l}" for c, l in cands)
    return "\n".join(lignes), autorises


SYSTEME_EXEMPLES = """Tu contrôles des exemples d'entreprises affichés sous une alerte réglementaire.
Ces entreprises sont réelles (elles viennent du registre officiel), mais elles ont été trouvées par leur
code d'activité, qui est parfois trompeur (ex. une chaîne de restauration rapide classée en « location
immobilière »). Pour chaque entreprise, dis si son nom est COHÉRENT avec le profil visé.
Retire une entreprise si :
- ce n'est pas une entreprise : administration, ministère, agence ou autorité publique, régulateur,
  organisation internationale, association (ex. « Agence fédérale des réseaux », « Autorité de… ») ;
- son nom évoque une autre activité que le profil (ex. « RESIDENCE… » pour des sociétés de gestion de fonds) ;
- ou tu sais qu'elle exerce principalement une autre activité (ex. Boralex = producteur d'énergie,
  McDonald's = restauration rapide, un cabinet de conseil RH pour des fonds d'investissement).
Garde-la si son nom correspond au profil, ou s'il est neutre (« SAS DUPONT », « BSP PROD ») et que tu ne
sais rien qui la contredise.
Réponds UNIQUEMENT en JSON : {"garder": [numéros des entreprises à garder]}"""


def message_exemples(analyse: dict, exemples: list[dict]) -> str:
    profils = "; ".join(f"{v['profil']} ({v.get('libelle_naf') or 'code inconnu'})" for v in analyse["visees"])
    lignes = [f"Texte : {analyse['titre_court']}", f"Profils visés : {profils}", "Entreprises :"]
    lignes += [f"{i}. {e['nom']} ({e['ville'] or e['pays']})" for i, e in enumerate(exemples, 1)]
    return "\n".join(lignes)


def filtrer_exemples(exemples: list[dict], rep: dict) -> list[dict]:
    """Ne fait QUE retirer : les entreprises gardées sont reprises telles quelles de la liste d'origine."""
    garder = set()
    for x in rep.get("garder", []) or []:
        try:
            garder.add(int(x))
        except (TypeError, ValueError):
            continue
    return [e for i, e in enumerate(exemples, 1) if i in garder]


def appliquer_relecture(analyse: dict, rep: dict, autorises: list[list[str]]) -> tuple[dict, bool, str]:
    """Applique la relecture. Le programme vérifie tout : code dans la liste autorisée et existant,
    hashtags seulement retirés (jamais ajoutés). Renvoie (analyse, utile, raison)."""
    choix = {}
    for p in rep.get("profils", []) or []:
        if isinstance(p, dict):
            try:
                choix[int(p.get("numero"))] = p
            except (TypeError, ValueError):
                continue
    visees = []
    for i, v in enumerate(analyse["visees"], 1):
        p = choix.get(i, {})
        code = str(p.get("code_naf") or "").strip().upper()
        ok = code in (autorises[i - 1] if i - 1 < len(autorises) else []) and naf.existe(code)
        mot = str(p.get("mot") or "").strip().lower()
        mot = mot if re.fullmatch(r"[a-zà-ÿ'-]{3,25}", mot) else None
        deps = p.get("departements") if isinstance(p.get("departements"), list) else []
        deps = [str(d).strip().upper() for d in deps if re.fullmatch(r"\d{2}|2A|2B|97[1-6]", str(d).strip().upper())]
        visees.append({**v, "code_naf": code if ok else None, "libelle_naf": naf.libelle(code) if ok else None,
                       "mot": mot if ok else None, "departements": ",".join(deps[:20]) if ok and deps else None})
    gardes = {str(h).strip().lower() for h in rep.get("hashtags", []) or []}
    hashtags = [h for h in analyse["hashtags"] if h.lower() in gardes] or analyse["hashtags"][:2]
    utile = rep.get("utile") is not False
    return {**analyse, "visees": visees, "hashtags": hashtags}, utile, str(rep.get("raison") or "")[:300]
