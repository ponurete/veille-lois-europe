"""
Enchaînement commun à tous les territoires : Collecteur -> Trieur -> Analyste.
(La publication est faite par publieur/publication.py.)
Chaque étape reprend les textes restés en file d'attente lors des exécutions précédentes.
"""

from __future__ import annotations

import datetime as dt
import json

from analyste import controler_chiffres, message_analyse, nettoyer_analyse, systeme_analyse
from analyste.entreprises import alleger_bruts, verifier_exemples
from analyste.relecture import (SYSTEME_EXEMPLES, SYSTEME_RELECTURE, appliquer_relecture, filtrer_exemples,
                                message_exemples, message_relecture)
from commun import db, secteurs
from commun.ia import ClientIA, ErreurIA, QuotaEpuise
from territoires import Territoire
from trieur import SYSTEME_TRI, message_tri, normaliser_categorie


def collecter(con, terr: Territoire, jour: dt.date | None = None) -> int:
    """Enregistre les nouveaux textes. Renvoie le nombre de nouveaux."""
    nouveaux = 0
    for t in terr.nouveaux_textes(jour):
        garder, raison = filtrer_avec_exclusions(terr, t["titre"], t["nature"])
        rectif = terr.est_rectificatif(t["source_id"], t["titre"])
        if rectif:
            statut, raison = "rectificatif", "correction d'un texte précédent"
        elif not garder:
            statut = "ecarte_regles"
        else:
            statut = "a_trier"
        if rectif and not garder and terr.code == "FR":   # rectificatif d'une nomination, etc. : inutile
            statut = "ecarte_regles"
        if db.ajouter_texte(con, id_=f"{terr.code}:{t['source_id']}", territoire=terr.code,
                            source_id=t["source_id"], titre=t["titre"], nature=t["nature"],
                            date_publication=t["date_publication"].isoformat(), lien=t["lien"],
                            statut=statut, raison=raison, est_rectificatif=statut == "rectificatif"):
            nouveaux += 1
            if t.get("contenu") is not None and statut != "ecarte_regles":
                # Source qui fournit déjà le texte intégral (ex. secours DILA) : on le garde tout de suite
                db.maj_texte(con, f"{terr.code}:{t['source_id']}", contenu=t["contenu"],
                             notice=t.get("notice", ""), nor=t.get("nor", ""))
    # Les règles ont pu être améliorées : on les réapplique à tout texte pas encore publié
    for statut in ("a_trier", "a_analyser", "analyse"):
        for l in db.textes_par_statut(con, terr.code, statut):
            garder, raison = filtrer_avec_exclusions(terr, l["titre"], l["nature"])
            if not garder:
                db.maj_texte(con, l["id"], statut="ecarte_regles", raison=raison)
            elif statut == "analyse" and l["analyse_json"]:
                raison = secteurs.exclu_par_analyse(json.loads(l["analyse_json"]))
                if raison:
                    db.maj_texte(con, l["id"], statut="ecarte_ia", categorie="ECARTE", raison=raison)
    return nouveaux


def filtrer_avec_exclusions(terr: Territoire, titre: str, nature: str) -> tuple[bool, str]:
    """Règles du territoire + secteurs que le lecteur ne suit pas (ex. agriculture)."""
    garder, raison = terr.filtrer(titre, nature)
    if garder:
        exclu = secteurs.exclu_par_titre(titre)
        if exclu:
            return False, exclu
    return garder, raison


def charger_contenu(con, terr: Territoire, ligne) -> tuple[str, str]:
    if ligne["contenu"] is not None and ligne["titre"].strip():
        return ligne["notice"] or "", ligne["contenu"] or ""
    c = terr.texte_complet(ligne["source_id"])
    champs = {"notice": c.get("notice", ""), "contenu": c.get("contenu", ""), "nor": c.get("nor", "")}
    if c.get("titre") and (not ligne["titre"].strip() or ligne["titre"].startswith("Rectificatif CELEX")):
        champs["titre"] = c["titre"]          # titre absent du flux : repris du texte lui-même
    db.maj_texte(con, ligne["id"], **champs)
    return champs["notice"], champs["contenu"]


def trier(con, terr: Territoire, ia: ClientIA, maxi: int | None = None, log=print) -> dict:
    stats = {"ENTREPRISES": 0, "CLIENTS": 0, "ECARTE": 0, "en_attente": 0}
    lignes = db.textes_par_statut(con, terr.code, "a_trier")
    limite = ia.config["limites_texte"]["tri"]
    for i, l in enumerate(lignes):
        if maxi is not None and i >= maxi:
            stats["en_attente"] += len(lignes) - i
            break
        try:
            notice, contenu = charger_contenu(con, terr, l)
            rep, modele = ia.demander_json("tri", SYSTEME_TRI + "\n" + secteurs.consigne_exclusion(),
                                           message_tri(l["titre"], l["nature"], notice, contenu[:1500], limite))
        except QuotaEpuise:
            log("   ⏳ Quotas IA épuisés : les textes restants seront triés à la prochaine exécution.")
            stats["en_attente"] += len(lignes) - i
            break
        except (ErreurIA, *terr.erreurs_source) as e:
            log(f"   ⚠️  {l['titre'][:70]}… : {e} (réessai plus tard)")
            stats["en_attente"] += 1
            continue
        cat = normaliser_categorie(rep.get("categorie"))
        if not cat:
            stats["en_attente"] += 1
            continue
        db.maj_texte(con, l["id"], categorie=cat, raison=str(rep.get("raison", ""))[:500], modele_tri=modele,
                     statut="ecarte_ia" if cat == "ECARTE" else "a_analyser")
        stats[cat] += 1
        log(f"   {'🏢' if cat == 'ENTREPRISES' else '👥' if cat == 'CLIENTS' else '🗑️ '} {cat:<11} {l['titre'][:90]}")
    return stats


def controler_exemples(ia: ClientIA, analyse: dict, exemples: list[dict], log=print) -> list[dict]:
    """Retire les exemples hors sujet. Si l'IA est indisponible : aucun exemple (prudence)."""
    if not exemples:
        return []
    try:
        rep, _ = ia.demander_json("relecture", SYSTEME_EXEMPLES, message_exemples(analyse, exemples))
    except (QuotaEpuise, ErreurIA) as e:
        log(f"   ⚠️  contrôle des exemples impossible ({str(e)[:80]}) : exemples retirés par prudence")
        return []
    return filtrer_exemples(exemples, rep)


def analyser(con, terr: Territoire, ia: ClientIA, maxi: int | None = None, log=print) -> dict:
    stats = {"analyses": 0, "en_attente": 0}
    lignes = db.textes_par_statut(con, terr.code, "a_analyser")
    limite = ia.config["limites_texte"]["analyse"]
    for i, l in enumerate(lignes):
        if maxi is not None and i >= maxi:
            stats["en_attente"] += len(lignes) - i
            break
        try:
            notice, contenu = charger_contenu(con, terr, l)
            extrait = terr.extrait_pour_ia(contenu, limite - len(notice) - 600)
            brut, modele = ia.demander_json(
                "analyse", systeme_analyse(l["categorie"], terr.pays, terr.nomenclature, terr.consigne_analyse),
                message_analyse(l["titre"], l["nature"], l["date_publication"], notice, extrait, limite))
        except QuotaEpuise:
            log("   ⏳ Quotas IA épuisés : les analyses restantes seront faites à la prochaine exécution.")
            stats["en_attente"] += len(lignes) - i
            break
        except (ErreurIA, *terr.erreurs_source) as e:
            log(f"   ⚠️  {l['titre'][:70]}… : {e} (réessai plus tard)")
            stats["en_attente"] += 1
            continue

        analyse = nettoyer_analyse(brut, l["date_publication"], contenu=contenu,
                                   delai_defaut=terr.delai_defaut, libelle_defaut=terr.libelle_defaut)
        officielle = terr.date_officielle(notice, contenu)
        if officielle:                       # date fournie par la source officielle : elle prime sur l'IA
            analyse["date_entree_vigueur"] = officielle
            analyse["date_estimee"], analyse["regle_date"] = False, "date officielle du journal officiel"
            analyse["echeances"] = [e for e in analyse["echeances"] if e["date"] != officielle]
        portee = terr.portee(contenu, brut)
        if portee is not None:
            analyse["portee"] = portee       # pays concernés ([] = tout le territoire)
        # Aucun chiffre qui ne figure pas dans le texte officiel
        analyse, bloquants = controler_chiffres(analyse, f"{l['titre']} {notice} {contenu}")
        if bloquants:
            log(f"   ⚠️  chiffre non vérifiable dans le titre ou le résumé ({'; '.join(bloquants)[:120]}), "
                f"nouvelle analyse plus tard")
            stats["en_attente"] += 1
            continue

        # Relecture : codes d'activité vérifiés dans la liste officielle, hashtags, utilité réelle
        try:
            msg, autorises = message_relecture(l["titre"], l["categorie"], analyse, notice or contenu[:1200],
                                               territoire=terr.nom)
            rep, _ = ia.demander_json("relecture", SYSTEME_RELECTURE, msg)
        except QuotaEpuise:
            log("   ⏳ Quotas IA épuisés : relecture reportée à la prochaine exécution.")
            stats["en_attente"] += len(lignes) - i
            break
        except ErreurIA as e:
            log(f"   ⚠️  relecture impossible ({e}), réessai plus tard")
            stats["en_attente"] += 1
            continue
        analyse, utile, raison = appliquer_relecture(analyse, rep, autorises)
        if not utile:
            db.maj_texte(con, l["id"], statut="ecarte_ia", categorie="ECARTE",
                         raison=f"écarté à la relecture : {raison}", modele_analyse=modele)
            stats["ecartes_relecture"] = stats.get("ecartes_relecture", 0) + 1
            log(f"   🗑️  écarté à la relecture : {l['titre'][:80]} ({raison[:100]})")
            continue
        exclu = secteurs.exclu_par_analyse(analyse)     # ex. texte qui ne vise que des exploitations agricoles
        if exclu:
            db.maj_texte(con, l["id"], statut="ecarte_ia", categorie="ECARTE", raison=exclu, modele_analyse=modele)
            log(f"   🗑️  {exclu} : {l['titre'][:80]}")
            continue
        # Rubrique (sujet Telegram) : choix de la relecture, vérifié, sinon déduction par le programme
        analyse["rubrique"] = secteurs.cle_valide(rep.get("rubrique")) or secteurs.rubrique_par_defaut(analyse)

        criteres = [{"code_naf": v["code_naf"], "mot": v.get("mot"),
                     "departements": v.get("departements") if terr.geographie else None}
                    for v in analyse["visees"] if v["code_naf"]]
        exemples, bruts = terr.exemples(criteres, analyse["concerne"]["tailles"])
        exemples = controler_exemples(ia, analyse, exemples, log)
        bruts = alleger_bruts(bruts)
        if verifier_exemples(exemples, bruts):     # garde-fou : ne devrait jamais arriver
            exemples = []
        db.maj_texte(con, l["id"], analyse_json=analyse, exemples_json=exemples, registre_brut_json=bruts,
                     modele_analyse=modele, statut="analyse")
        stats["analyses"] += 1
        log(f"   ✅ analysé ({modele}) : {analyse['titre_court'] or l['titre'][:80]}")
    return stats
