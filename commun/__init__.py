"""Outils partagés par les 4 agents : base de données, IA, configuration."""

import json
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent

# Utiliser les certificats de confiance du système (nécessaire avec un antivirus qui
# inspecte les connexions, comme Norton). La vérification de sécurité reste active.
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass


def charger_config(nom: str) -> dict:
    with open(RACINE / "config" / nom, encoding="utf-8") as f:
        return json.load(f)
