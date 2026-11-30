"""Tests de la vérification des codes NAF et de la relecture."""

from analyste.relecture import appliquer_relecture, message_relecture
from commun import naf


def test_nomenclature_officielle():
    assert len(naf.table()) == 732
    assert naf.libelle("11.02B") == "Vinification"
    assert not naf.existe("99.99X")


def test_candidats_contiennent_le_bon_code():
    # L'IA avait proposé 11.05Z (bière) pour des vignerons : la bonne réponse doit être proposée
    codes = [c for c, _ in naf.candidats("11.05Z", "vignerons indépendants producteurs de vin")]
    assert "11.02B" in codes and "01.21Z" in codes
    codes = [c for c, _ in naf.candidats("47.11Z", "pharmacies d'officine")]
    assert "47.73Z" in codes


def _analyse():
    return {"en_bref": "x", "ce_qui_change": ["y"], "hashtags": ["#Agriculture", "#RSE", "#Normes"],
            "visees": [{"profil": "vignerons", "code_naf": "11.05Z", "libelle_naf": ""},
                       {"profil": "patients", "code_naf": None, "libelle_naf": ""}]}


def test_relecture_ne_garde_que_des_codes_autorises():
    a = _analyse()
    _, autorises = message_relecture("t", "ENTREPRISES", a, "")
    rep = {"profils": [{"numero": 1, "code_naf": "11.02B", "mot": "Riceys", "departements": ["10", "XX"]},
                       {"numero": 2, "code_naf": "86.10Z"}],
           "hashtags": ["#Agriculture", "#Normes", "#Inventé"], "utile": True}
    r, utile, _ = appliquer_relecture(a, rep, autorises)
    assert utile
    assert r["visees"][0]["code_naf"] == "11.02B" and r["visees"][0]["libelle_naf"] == "Vinification"
    assert r["visees"][0]["mot"] == "riceys" and r["visees"][0]["departements"] == "10"  # « XX » rejeté
    assert r["visees"][1]["code_naf"] is None          # code hors de la liste proposée : refusé
    assert r["hashtags"] == ["#Agriculture", "#Normes"]  # retrait seulement, jamais d'ajout


def test_controle_exemples_ne_fait_que_retirer():
    from analyste.relecture import filtrer_exemples
    ex = [{"nom": "MCDONALD'S FRANCE", "identifiant": "1"}, {"nom": "SCI DES LOCAUX", "identifiant": "2"}]
    # L'IA garde le n°2 et tente d'ajouter un n°7 inexistant : seul le n°2 reste, tel quel
    assert filtrer_exemples(ex, {"garder": [2, 7, "x"]}) == [ex[1]]
    assert filtrer_exemples(ex, {}) == []


def test_relecture_peut_ecarter():
    a = _analyse()
    _, autorises = message_relecture("t", "ENTREPRISES", a, "")
    _, utile, raison = appliquer_relecture(a, {"utile": False, "raison": "organisation interne"}, autorises)
    assert not utile and raison == "organisation interne"
