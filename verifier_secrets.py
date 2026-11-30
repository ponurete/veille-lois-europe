"""
Vérifie qu'AUCUNE clé secrète ne part dans le dépôt public avant chaque commit.

  python verifier_secrets.py            -> vérifie tous les fichiers suivis par git
  python verifier_secrets.py --indexes  -> vérifie seulement les fichiers prêts à être enregistrés (commit)

Cherche : les valeurs exactes des secrets (lues dans .env ou dans l'environnement) et les formes
reconnaissables (jeton Telegram, clés Groq / Google). Refuse le commit (code de sortie 1) si trouvé.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

NOMS_SECRETS = ["PISTE_CLIENT_ID", "PISTE_CLIENT_SECRET", "GROQ_API_KEY", "GEMINI_API_KEY", "TELEGRAM_BOT_TOKEN",
                "COMPANIES_HOUSE_API_KEY"]
MOTIFS = [
    (re.compile(rb"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"), "jeton de bot Telegram"),
    (re.compile(rb"\bgsk_[A-Za-z0-9]{20,}"), "clé Groq"),
    (re.compile(rb"\bAIza[0-9A-Za-z_-]{30,}"), "clé Google"),
    (re.compile(rb"\bAQ\.[0-9A-Za-z_-]{30,}"), "clé Google"),
]


def valeurs_secretes() -> dict[str, bytes]:
    vals = {}
    if os.path.exists(".env"):
        for ligne in open(".env", encoding="utf-8"):
            m = re.match(r"^\s*([A-Z_]+)\s*=\s*(.+?)\s*$", ligne)
            if m and m[1] in NOMS_SECRETS and len(m[2]) >= 12:
                vals[m[1]] = m[2].encode()
    for nom in NOMS_SECRETS:
        v = os.getenv(nom, "").strip()
        if len(v) >= 12:
            vals[nom] = v.encode()
    return vals


def fichiers(indexes: bool) -> list[str]:
    cmd = ["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"] if indexes else ["git", "ls-files"]
    sortie = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    return [f for f in sortie.splitlines() if f.strip()]


def main() -> int:
    indexes = "--indexes" in sys.argv
    secrets = valeurs_secretes()
    problemes = []
    for f in fichiers(indexes):
        if f == ".env" or f.endswith("/.env"):
            problemes.append(f"{f} : le fichier .env ne doit JAMAIS être publié")
            continue
        try:
            contenu = open(f, "rb").read()
        except OSError:
            continue
        for nom, val in secrets.items():
            if val in contenu:
                problemes.append(f"{f} : contient la valeur de {nom}")
        for motif, quoi in MOTIFS:
            if motif.search(contenu):
                problemes.append(f"{f} : ressemble à une {quoi}")
    if problemes:
        print("❌ SECRET DÉTECTÉ — enregistrement bloqué :")
        for p in problemes:
            print("   - " + p)
        return 1
    print("✅ Aucun secret dans les fichiers vérifiés.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
