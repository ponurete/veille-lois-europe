"""
PROGRAMME PRINCIPAL — lancé automatiquement toutes les 30 minutes par GitHub Actions.

Pour chaque territoire : Collecteur -> Trieur -> Analyste -> Publieur (alertes, rappels, rectificatifs).
Robustesse :
  - une source en panne ne bloque jamais les autres territoires ;
  - message Telegram privé si le logiciel plante deux fois de suite, ou si une source est injoignable
    depuis plus de 24 h, ou si la file d'attente dépasse durablement la capacité gratuite de l'IA.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
import traceback

from dotenv import load_dotenv

from commun import db
from commun.ia import ClientIA
from publieur import charger_config
from publieur.format import e
from publieur.publication import envoyer_rappels, publier_alertes, traiter_rectificatifs
from publieur.telegram import ClientTelegram, ErreurTelegram

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# Nombre maximum de textes envoyés à l'IA par exécution et par territoire (une exécution doit rester
# courte ; le reste attend l'exécution suivante, 30 minutes plus tard)
MAX_TRI_PAR_EXECUTION = 60
MAX_ANALYSES_PAR_EXECUTION = 12
SEUIL_FILE_ATTENTE = 150


def maintenant() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def prevenir(tg: ClientTelegram | None, cfg: dict, texte: str) -> None:
    """Message privé à l'administrateur seul."""
    print(f"🔔 {texte}")
    if tg and cfg.get("admin_chat_id"):
        try:
            tg.envoyer(cfg["admin_chat_id"], f"🔔 <b>Veille lois Europe</b>\n{e(texte)}")
        except ErreurTelegram as ex:
            print(f"   (message privé impossible : {ex})")


def surveiller_source(con, tg, cfg, source: str, ok: bool, erreur: str = "") -> None:
    if ok:
        db.ecrire_etat(con, f"source_ok:{source}", maintenant().isoformat())
        db.ecrire_etat(con, f"source_alerte:{source}", None)
        return
    dernier = db.lire_etat(con, f"source_ok:{source}")
    if dernier is None:
        db.ecrire_etat(con, f"source_ok:{source}", maintenant().isoformat())
        return
    if maintenant() - dt.datetime.fromisoformat(dernier) > dt.timedelta(hours=24) \
            and not db.lire_etat(con, f"source_alerte:{source}"):
        prevenir(tg, cfg, f"La source {source} est injoignable depuis plus de 24 h. Dernière erreur : {erreur[:300]}")
        db.ecrire_etat(con, f"source_alerte:{source}", maintenant().isoformat())


def traiter_france(con, tg, cfg, ia, publier: bool) -> None:
    import pipeline_france as p
    from collecteur.france import ClientLegifrance, ErreurLegifrance

    print("\n🇫🇷 FRANCE")
    try:
        legi = ClientLegifrance()
        n = p.collecter(con, legi)
        surveiller_source(con, tg, cfg, "Légifrance (JORF)", True)
        print(f"   {n} nouveaux textes")
    except ErreurLegifrance as ex:
        print(f"   ❌ Légifrance : {ex}")
        surveiller_source(con, tg, cfg, "Légifrance (JORF)", False, str(ex))
        legi = None
    if legi and ia.utilisable("tri"):
        s = p.trier(con, legi, ia, maxi=MAX_TRI_PAR_EXECUTION)
        print(f"   tri : {s}")
    if legi and ia.utilisable("analyse"):
        s = p.analyser(con, legi, ia, maxi=MAX_ANALYSES_PAR_EXECUTION)
        print(f"   analyse : {s}")

    groupe = cfg["territoires"].get("FR")
    if not (publier and tg and groupe):
        print("   (publication désactivée ou groupe Telegram France non installé)")
        return
    publier_alertes(con, tg, groupe, "FR")
    envoyer_rappels(con, tg, groupe, "FR")
    if legi:
        traiter_rectificatifs(con, tg, ia, groupe, "FR", lambda l: p.charger_contenu(con, legi, l))


TERRITOIRES = {"FR": traiter_france}


def main() -> int:
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--sans-publication", action="store_true", help="tout faire sauf publier sur Telegram")
    args = ap.parse_args()

    con = db.connecter()
    cfg = charger_config()
    try:
        tg = ClientTelegram()
    except ErreurTelegram as ex:
        print(f"⚠️  {ex}")
        tg = None
    ia = ClientIA(con, "FR")
    for m in ia.verifier():
        print(m)

    plantage = False
    for code, traiter in TERRITOIRES.items():
        ia.territoire = code
        try:
            traiter(con, tg, cfg, ia, publier=not args.sans_publication)
        except Exception:                       # un territoire en panne ne bloque pas les autres
            plantage = True
            print(f"❌ Plantage pendant le territoire {code} :\n{traceback.format_exc()}")

    # Plantages consécutifs
    nb = int(db.lire_etat(con, "plantages_consecutifs", "0")) + 1 if plantage else 0
    db.ecrire_etat(con, "plantages_consecutifs", nb)
    if nb == 2 or (nb > 2 and nb % 48 == 0):
        prevenir(tg, cfg, f"Le logiciel a planté {nb} fois de suite. Consultez le journal des exécutions "
                          "sur GitHub (onglet Actions).")

    # File d'attente trop longue = la capacité gratuite de l'IA ne suit plus
    attente = con.execute("SELECT COUNT(*) FROM textes WHERE statut IN ('a_trier','a_analyser')").fetchone()[0]
    aujourd_hui = dt.date.today().isoformat()
    if attente > SEUIL_FILE_ATTENTE and db.lire_etat(con, "alerte_file") != aujourd_hui:
        prevenir(tg, cfg, f"{attente} textes attendent l'IA : la capacité gratuite ne suit plus. "
                          "Il faudra ajouter des modèles gratuits ou réduire le volume (on en parlera).")
        db.ecrire_etat(con, "alerte_file", aujourd_hui)

    db.alleger(con)

    print("\n🤖 Appels IA aujourd'hui, par territoire :")
    for r in db.bilan_appels_ia(con):
        print(f"   {r['territoire']} · {r['tache']:<9} · {r['fournisseur']}:{r['modele']} : "
              f"{r['reussis']} réussis, {r['echecs']} échecs")
    print(f"   File d'attente IA : {attente} texte(s)")
    return 1 if plantage else 0


if __name__ == "__main__":
    sys.exit(main())
