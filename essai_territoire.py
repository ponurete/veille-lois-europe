"""
ESSAI LOCAL d'un territoire, SANS publier sur Telegram : collecte + tri + analyse, puis aperçu des alertes.
(En production, c'est main.py qui tourne sur GitHub.)

Utilisation :
    python essai_territoire.py EU               -> Union européenne
    python essai_territoire.py FR --max-ia 5    -> France, 5 textes maximum envoyés à l'IA
"""

import argparse
import sys

from dotenv import load_dotenv

import pipeline as p
from analyste.apercu import apercu
from commun import db
from commun.ia import ClientIA
from territoires import TERRITOIRES

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def main() -> int:
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("territoire", choices=list(TERRITOIRES))
    ap.add_argument("--max-ia", type=int, default=None)
    ap.add_argument("--base", default="essai.db",
                    help="base d'essai séparée (la vraie base veille.db est gérée par GitHub)")
    args = ap.parse_args()

    terr = TERRITOIRES[args.territoire]()
    con = db.connecter(args.base)
    ia = ClientIA(con, terr.code)
    for m in ia.verifier():
        print(m)
    print(f"\n📥 Collecte {terr.nom}")
    try:
        print(f"   {p.collecter(con, terr)} nouveaux textes")
    except terr.erreurs_source as ex:
        print(f"❌ {ex}")
        return 1
    print("\n🔎 Tri")
    print("  ", p.trier(con, terr, ia, maxi=args.max_ia))
    print("\n🧠 Analyse")
    print("  ", p.analyser(con, terr, ia, maxi=args.max_ia))
    print("\n" + "=" * 80)
    for l in db.textes_par_statut(con, terr.code, "analyse"):
        print(apercu(l) + "\n" + "-" * 80)
    print("\n📊 Bilan :")
    for r in con.execute("SELECT statut, COUNT(*) n FROM textes WHERE territoire=? GROUP BY statut ORDER BY n DESC",
                         (terr.code,)):
        print(f"   {r['statut']:<28} {r['n']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
