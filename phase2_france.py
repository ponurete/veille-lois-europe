"""
PHASE 2 — France : collecte + tri (3 catégories) + analyse complète + exemples réels vérifiés,
le tout enregistré dans veille.db. Affiche le résultat dans le terminal.

Utilisation :
    python phase2_france.py                 -> derniers JO parus
    python phase2_france.py 2026-11-28      -> JO d'une date précise
    python phase2_france.py --max-ia 5      -> limiter le nombre de textes envoyés à l'IA (tests)
"""

import argparse
import datetime as dt
import sys

from dotenv import load_dotenv

from analyste.apercu import apercu
from collecteur.france import ClientLegifrance, ErreurLegifrance
from commun import db
from commun.ia import ClientIA
import pipeline_france as p

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def main() -> int:
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("date", nargs="?", help="AAAA-MM-JJ")
    ap.add_argument("--max-ia", type=int, default=None, help="nombre maximum de textes envoyés à l'IA")
    args = ap.parse_args()
    jour = dt.date.fromisoformat(args.date) if args.date else None

    con = db.connecter()
    try:
        legi = ClientLegifrance()
    except ErreurLegifrance as e:
        print(f"❌ {e}")
        return 1
    ia = ClientIA(con, p.TERRITOIRE)
    for m in ia.verifier():
        print(m)

    print("\n📥 1/3 Collecte (Agent Collecteur)")
    try:
        n = p.collecter(con, legi, jour)
    except ErreurLegifrance as e:
        print(f"❌ Légifrance : {e}")
        return 1
    print(f"   {n} nouveaux textes enregistrés")

    print("\n🔎 2/3 Tri (Agent Trieur)")
    if ia.utilisable("tri"):
        s = p.trier(con, legi, ia, maxi=args.max_ia)
        print(f"   ENTREPRISES {s['ENTREPRISES']} · CLIENTS {s['CLIENTS']} · ÉCARTÉS {s['ECARTE']} · "
              f"en attente {s['en_attente']}")
    else:
        print("   ⏸️  Pas de clé d'IA : les textes restent en file d'attente (rien n'est perdu).")

    print("\n🧠 3/3 Analyse (Agent Analyste)")
    if ia.utilisable("analyse"):
        s = p.analyser(con, legi, ia, maxi=args.max_ia)
        print(f"   {s['analyses']} analyses · en attente {s['en_attente']}")
    else:
        print("   ⏸️  Pas de clé d'IA : analyses en attente.")

    print("\n" + "=" * 80 + "\nAPERÇU DES ALERTES (analysées, pas encore publiées)\n" + "=" * 80)
    for l in db.textes_par_statut(con, p.TERRITOIRE, "analyse"):
        print(f"\n--- {'🚨 Alertes entreprises' if l['categorie'] == 'ENTREPRISES' else '👥 Lois clients'} ---")
        print(apercu(l))

    print("\n📊 Bilan de la base :")
    for r in con.execute("SELECT statut, COUNT(*) n FROM textes WHERE territoire=? GROUP BY statut ORDER BY n DESC",
                         (p.TERRITOIRE,)):
        print(f"   {r['statut']:<15} {r['n']}")
    print("\n🤖 Appels IA aujourd'hui (par territoire) :")
    for r in db.bilan_appels_ia(con):
        print(f"   {r['territoire']} · {r['tache']:<8} · {r['fournisseur']}:{r['modele']} : "
              f"{r['reussis']} réussis, {r['echecs']} échecs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
