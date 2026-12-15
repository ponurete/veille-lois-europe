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
    db.ecrire_etat(con, f"source_erreur:{source}", f"{maintenant():%d/%m/%Y %H:%M} UTC — {erreur[:300]}")
    dernier = db.lire_etat(con, f"source_ok:{source}")
    if dernier is None:
        db.ecrire_etat(con, f"source_ok:{source}", maintenant().isoformat())
        return
    if maintenant() - dt.datetime.fromisoformat(dernier) > dt.timedelta(hours=24) \
            and not db.lire_etat(con, f"source_alerte:{source}"):
        prevenir(tg, cfg, f"La source {source} est injoignable depuis plus de 24 h. Dernière erreur : {erreur[:300]}")
        db.ecrire_etat(con, f"source_alerte:{source}", maintenant().isoformat())


def traiter(con, tg, cfg, ia, terr, publier: bool) -> None:
    import pipeline as p

    print(f"\n{terr.nom}")
    source_ok = True
    try:
        n = p.collecter(con, terr)
        surveiller_source(con, tg, cfg, terr.nom, True)
        print(f"   {n} nouveaux textes")
    except terr.erreurs_source as ex:
        print(f"   ❌ Source injoignable : {ex}")
        surveiller_source(con, tg, cfg, terr.nom, False, str(ex))
        source_ok = False
    if source_ok and ia.utilisable("tri"):
        print(f"   tri : {p.trier(con, terr, ia, maxi=MAX_TRI_PAR_EXECUTION)}")
    if source_ok and ia.utilisable("analyse"):
        print(f"   analyse : {p.analyser(con, terr, ia, maxi=MAX_ANALYSES_PAR_EXECUTION)}")

    groupe = cfg["territoires"].get(terr.code)
    if not (publier and tg and groupe):
        print(f"   (publication désactivée ou groupe Telegram {terr.nom} non installé : alertes gardées en attente)")
        return
    # Trois étapes indépendantes : un problème dans l'une n'empêche pas les autres
    etapes = [
        ("alertes", lambda: publier_alertes(con, tg, groupe, terr.code, afficher_pays=terr.afficher_pays,
                                            nomenclature=terr.nomenclature_affichee)),
        ("rappels", lambda: envoyer_rappels(con, tg, groupe, terr.code)),
    ]
    if source_ok:
        etapes.append(("rectificatifs", lambda: traiter_rectificatifs(
            con, tg, ia, groupe, terr.code, lambda l: p.charger_contenu(con, terr, l),
            trouver_origine=lambda l: terr.origine_du_rectificatif(con, l))))
    echecs = []
    for nom, etape in etapes:
        try:
            etape()
        except Exception:
            echecs.append(nom)
            print(f"   ❌ Étape « {nom} » en échec :\n{traceback.format_exc()}")
    if echecs:
        raise RuntimeError(f"étapes en échec pour {terr.nom} : {', '.join(echecs)}")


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

    from territoires import TERRITOIRES

    plantage = False
    for code, classe in TERRITOIRES.items():
        ia.territoire = code
        try:
            traiter(con, tg, cfg, ia, classe(), publier=not args.sans_publication)
        except Exception:                       # un territoire en panne ne bloque pas les autres
            plantage = True
            print(f"❌ Plantage pendant le territoire {code} :\n{traceback.format_exc()}")

    # Sujets créés pendant l'exécution (rubriques par secteur) : on mémorise leurs numéros
    from publieur import enregistrer_config
    enregistrer_config(cfg)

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
    import os
    if not os.getenv("VEILLE_DB"):          # essai sur une copie de la base : le tableau de bord ne bouge pas
        ecrire_etat_md(con, plantage, attente)
    return 1 if plantage else 0


def ecrire_etat_md(con, plantage: bool, attente: int) -> None:
    """Petit tableau de bord texte (etat.md), lisible directement sur la page GitHub du dépôt.
    Volontairement limité à la journée : il change au plus quelques fois par jour."""
    from territoires import TERRITOIRES
    jour = dt.date.today()
    lignes = [f"# État de la veille — {jour:%d/%m/%Y}", "",
              "| Territoire | Source | Dernier succès | Dernière erreur | Alertes publiées aujourd'hui |",
              "|---|---|---|---|---|"]
    for code, classe in TERRITOIRES.items():
        nom = classe.nom
        ok = db.lire_etat(con, f"source_ok:{nom}") or db.lire_etat(con, "source_ok:Légifrance (JORF)") if code == "FR" \
            else db.lire_etat(con, f"source_ok:{nom}")
        ok_txt = dt.datetime.fromisoformat(ok).astimezone().strftime("%d/%m %Hh%M") if ok else "—"
        en_panne = ok is None or dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(ok) > dt.timedelta(hours=6)
        err = db.lire_etat(con, f"source_erreur:{nom}") or "—"
        n = con.execute("""SELECT COUNT(*) FROM messages_telegram m JOIN textes t ON t.id=m.texte_id
                           WHERE t.territoire=? AND m.type='alerte' AND substr(m.envoye_le,1,10)=?""",
                        (code, jour.isoformat())).fetchone()[0]
        lignes.append(f"| {nom} | {'⚠️ en panne' if en_panne else '✅'} | {ok_txt} | {err if en_panne else '—'} | {n} |")
    lignes += ["", f"- Textes en attente de l'IA : {attente}",
               f"- Plantages consécutifs : {db.lire_etat(con, 'plantages_consecutifs', '0')}", "",
               "## Appels à l'IA aujourd'hui", "", "| Territoire | Tâche | Modèle | Réussis | Échecs |", "|---|---|---|---|---|"]
    for r in db.bilan_appels_ia(con):
        lignes.append(f"| {r['territoire']} | {r['tache']} | {r['fournisseur']}:{r['modele']} | {r['reussis']} | {r['echecs']} |")
    from commun import RACINE
    (RACINE / "etat.md").write_text("\n".join(lignes) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
