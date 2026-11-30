"""Tests de lecture des réponses Légifrance, sans internet (réponses imitées)."""

import datetime as dt

from collecteur.france import (
    analyser_derniers_numeros, analyser_sommaire, choisir_numero, deviner_nature,
)

# 27/11/2026 à 00:00 heure de Paris = 26/11/2026 23:00 UTC
MS_27_NOV = int(dt.datetime(2026, 11, 26, 23, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
MS_26_NOV = MS_27_NOV - 86_400_000


def test_derniers_numeros_tries_et_dates():
    rep = {"containers": [
        {"id": "JORFCONT2", "titre": "JORF n°0275 du 26 novembre 2026", "datePubli": MS_26_NOV},
        {"id": "JORFCONT3", "titre": "JORF n°0276 du 27 novembre 2026", "datePubli": MS_27_NOV},
        {"id": "", "datePubli": MS_27_NOV},          # invalide : ignoré
    ]}
    nums = analyser_derniers_numeros(rep)
    assert [n.id for n in nums] == ["JORFCONT3", "JORFCONT2"]
    assert choisir_numero(nums, dt.date(2026, 11, 27)).id == "JORFCONT3"
    assert choisir_numero(nums, dt.date(2026, 11, 1)) is None


def test_sommaire_arbre_imbrique_et_doublons():
    rep = {"items": [{
        "titre": "Lois",
        "liensTxt": [{"id": "JORFTEXT1", "titre": "LOI n° 2026-1 du 26 novembre 2026 relative à X"}],
        "sections": [{
            "titre": "Ministère de l'économie",
            "liensTxt": [
                {"id": "JORFTEXT2", "titre": "Décret n° 2026-2 du 25 novembre 2026"},
                {"id": "JORFTEXT2", "titre": "Décret n° 2026-2 du 25 novembre 2026"},   # doublon
                {"id": "JORFTEXT3", "title": "Arrêté du 20 novembre 2026 portant nomination"},
            ],
        }],
    }]}
    textes = analyser_sommaire(rep, dt.date(2026, 11, 27))
    assert [t.id for t in textes] == ["JORFTEXT1", "JORFTEXT2", "JORFTEXT3"]
    assert [t.nature for t in textes] == ["Loi", "Décret", "Arrêté"]
    assert textes[0].lien == "https://www.legifrance.gouv.fr/jorf/id/JORFTEXT1"


def test_nature():
    assert deviner_nature("LOI organique n° 2026-3") == "Loi organique"
    assert deviner_nature("Ordonnance n° 2026-4") == "Ordonnance"
    assert deviner_nature("Rectificatif au JORF") == "Rectificatif"
    assert deviner_nature("Texte bizarre") == "Autre"
