"""
Enchaînement des agents pour la France : Collecteur -> Trieur -> Analyste (-> Publieur en phase 3).
Chaque étape reprend les textes restés en file d'attente lors des exécutions précédentes.
"""

from __future__ import annotations

import datetime as dt

from analyste import controler_chiffres, message_analyse, nettoyer_analyse, systeme_analyse
from analyste.entreprises import alleger_bruts, exemples_france, verifier_exemples
from analyste.relecture import (SYSTEME_EXEMPLES, SYSTEME_RELECTURE, appliquer_relecture, filtrer_exemples,
                                message_exemples, message_relecture)
from collecteur.france import ClientLegifrance, ErreurLegifrance, choisir_numero
from commun import db
from commun.ia import ClientIA, ErreurIA, QuotaEpuise
from trieur import SYSTEME_TRI, est_rectificatif, filtrer_france, message_tri, normaliser_categorie

TERRITOIRE = "FR"


def collecter(con, legi: ClientLegifrance, jour: dt.date | None = None, log=print) -> int:
    """Enregistre les nouveaux textes du JO (du jour, ou le dernier paru). Renvoie le nombre de nouveaux."""
    numeros = legi.derniers_numeros(combien=10)
    numero = choisir_numero(numeros, jour) if jour else None
    a_lire = [numero] if numero else numeros[:3]   # sans date : les 3 derniers JO (rattrapage)
    nouveaux = 0
    for n in a_lire:
        for t in legi.textes_du_numero(n):
            garder, raison = filtrer_france(t.titre, t.nature)
            if not garder:
                statut = "ecarte_regles"
            elif est_rectificatif(t.titre):
                statut, raison = "rectificatif", "correction d'un texte précédent"
            else:
                statut = "a_trier"
            if db.ajouter_texte(con, id_=f"{TERRITOIRE}:{t.id}", territoire=TERRITOIRE, source_id=t.id,
                                titre=t.titre, nature=t.nature, date_publication=t.date_publication.isoformat(),
                                lien=t.lien, statut=statut, raison=raison,
                                est_rectificatif=statut == "rectificatif"):
                nouveaux += 1
        log(f"   {n.titre} : lu")
    # Les règles ont pu être améliorées : on les réapplique à tout texte pas encore publié
    for statut in ("a_trier", "a_analyser", "analyse"):
        for l in db.textes_par_statut(con, TERRITOIRE, statut):
            garder, raison = filtrer_france(l["titre"], l["nature"])
            if not garder:
                db.maj_texte(con, l["id"], statut="ecarte_regles", raison=raison)
    return nouveaux


def charger_contenu(con, legi, ligne) -> tuple[str, str]:
    return _charger_contenu(con, legi, ligne)


def _charger_contenu(con, legi, ligne) -> tuple[str, str]:
    if ligne["contenu"] is not None:
        return ligne["notice"] or "", ligne["contenu"] or ""
    c = legi.texte_complet(ligne["source_id"])
    db.maj_texte(con, ligne["id"], notice=c["notice"], contenu=c["contenu"], nor=c["nor"])
    return c["notice"], c["contenu"]


def trier(con, legi, ia: ClientIA, maxi: int | None = None, log=print) -> dict:
    stats = {"ENTREPRISES": 0, "CLIENTS": 0, "ECARTE": 0, "en_attente": 0}
    lignes = db.textes_par_statut(con, TERRITOIRE, "a_trier")
    limite = ia.config["limites_texte"]["tri"]
    for i, l in enumerate(lignes):
        if maxi is not None and i >= maxi:
            stats["en_attente"] += len(lignes) - i
            break
        try:
            notice, contenu = _charger_contenu(con, legi, l)
            rep, modele = ia.demander_json("tri", SYSTEME_TRI,
                                           message_tri(l["titre"], l["nature"], notice, contenu[:1200], limite))
        except QuotaEpuise:
            log("   ⏳ Quotas IA épuisés : les textes restants seront triés à la prochaine exécution.")
            stats["en_attente"] += len(lignes) - i
            break
        except (ErreurIA, ErreurLegifrance) as e:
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


def analyser(con, legi, ia: ClientIA, maxi: int | None = None, log=print) -> dict:
    stats = {"analyses": 0, "en_attente": 0}
    lignes = db.textes_par_statut(con, TERRITOIRE, "a_analyser")
    limite = ia.config["limites_texte"]["analyse"]
    for i, l in enumerate(lignes):
        if maxi is not None and i >= maxi:
            stats["en_attente"] += len(lignes) - i
            break
        try:
            notice, contenu = _charger_contenu(con, legi, l)
            brut, modele = ia.demander_json(
                "analyse", systeme_analyse(l["categorie"]),
                message_analyse(l["titre"], l["nature"], l["date_publication"], notice, contenu, limite))
        except QuotaEpuise:
            log("   ⏳ Quotas IA épuisés : les analyses restantes seront faites à la prochaine exécution.")
            stats["en_attente"] += len(lignes) - i
            break
        except (ErreurIA, ErreurLegifrance) as e:
            log(f"   ⚠️  {l['titre'][:70]}… : {e} (réessai plus tard)")
            stats["en_attente"] += 1
            continue

        analyse = nettoyer_analyse(brut, l["date_publication"])
        # Aucun chiffre qui ne figure pas dans le texte officiel
        analyse, bloquants = controler_chiffres(analyse, f"{l['titre']} {notice} {contenu}")
        if bloquants:
            log(f"   ⚠️  chiffre non vérifiable dans le titre ou le résumé ({'; '.join(bloquants)[:120]}), "
                f"nouvelle analyse plus tard")
            stats["en_attente"] += 1
            continue

        # Relecture : codes NAF vérifiés dans la liste officielle, hashtags, utilité réelle
        try:
            msg, autorises = message_relecture(l["titre"], l["categorie"], analyse, notice)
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

        criteres = [{"code_naf": v["code_naf"], "mot": v.get("mot"), "departements": v.get("departements")}
                    for v in analyse["visees"] if v["code_naf"]]
        exemples, bruts = exemples_france(criteres, analyse["concerne"]["tailles"])
        exemples = controler_exemples(ia, analyse, exemples, log)
        bruts = alleger_bruts(bruts)
        if verifier_exemples(exemples, bruts):     # garde-fou : ne devrait jamais arriver
            exemples = []
        db.maj_texte(con, l["id"], analyse_json=analyse, exemples_json=exemples, registre_brut_json=bruts,
                     modele_analyse=modele, statut="analyse")
        stats["analyses"] += 1
        log(f"   ✅ analysé ({modele}) : {analyse['titre_court'] or l['titre'][:80]}")
    return stats
