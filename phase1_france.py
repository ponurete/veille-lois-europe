"""
PHASE 1 — Affiche dans le terminal la liste des textes du Journal officiel (JORF) du jour.

Utilisation :
    python phase1_france.py               -> JO d'aujourd'hui (ou le dernier paru s'il n'y en a pas aujourd'hui)
    python phase1_france.py 2026-11-20    -> JO d'une date précise
"""

import datetime as dt
import sys

from dotenv import load_dotenv

from collecteur.france import ClientLegifrance, ErreurLegifrance, choisir_numero

# Affichage correct des accents et emojis dans le terminal Windows
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def main() -> int:
    load_dotenv()  # lit le fichier .env (vos identifiants secrets)

    if len(sys.argv) > 1:
        try:
            jour = dt.date.fromisoformat(sys.argv[1])
        except ValueError:
            print("Date invalide. Format attendu : AAAA-MM-JJ, par exemple 2026-11-20.")
            return 1
        date_imposee = True
    else:
        jour = dt.date.today()
        date_imposee = False

    try:
        client = ClientLegifrance()
        print(f"🔐 Connexion à Légifrance ({client.env})…")
        numeros = client.derniers_numeros(combien=30)
        if not numeros:
            print("Aucun Journal officiel renvoyé par l'API.")
            return 1

        numero = choisir_numero(numeros, jour)
        if numero is None:
            if date_imposee:
                print(f"Pas de Journal officiel le {jour:%d/%m/%Y} (ou trop ancien pour cette recherche).")
                return 1
            numero = numeros[0]
            print(f"ℹ️  Pas encore de JO aujourd'hui ({jour:%d/%m/%Y}) : j'affiche le dernier paru.")

        textes = client.textes_du_numero(numero)
    except ErreurLegifrance as e:
        print(f"❌ {e}")
        return 1

    print()
    print(f"📰 {numero.titre or 'Journal officiel'} — {numero.date_publication:%d/%m/%Y}")
    print(f"   {len(textes)} textes publiés")
    print("-" * 80)
    for i, t in enumerate(textes, 1):
        print(f"{i:>3}. [{t.nature}] {t.titre}")
        print(f"     {t.lien}")
    print("-" * 80)

    # Petit récapitulatif par type de texte
    compte: dict[str, int] = {}
    for t in textes:
        compte[t.nature] = compte.get(t.nature, 0) + 1
    print("Répartition : " + ", ".join(f"{n} {k}" for k, n in sorted(compte.items(), key=lambda x: -x[1])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
