"""Tests de la phase 2 (sans internet ni IA : tout est imité)."""

import datetime as dt
import json

import pytest

from analyste import nettoyer_analyse, pastille
from analyste import entreprises as ent
from commun import db
from commun.ia import ClientIA, QuotaEpuise, _Quota429, extraire_json
from trieur import filtrer_france, est_rectificatif, normaliser_categorie


# ---------- Règles de tri ----------

@pytest.mark.parametrize("titre,nature,garde", [
    ("Arrêté du 24 novembre 2026 portant nomination d'une notaire salariée", "Arrêté", False),
    ("Décision du 26 novembre 2026 portant délégation de signature (contrôle général des armées)", "Décision", False),
    ("Arrêté du 26 novembre 2026 autorisant au titre de l'année 2027 l'ouverture de concours externes", "Arrêté", False),
    ("Arrêté du 27 novembre 2026 portant reconnaissance de l'état de catastrophe naturelle", "Arrêté", False),
    ("Décret du 26 novembre 2026 portant radiation des cadres (corps des mines)", "Décret", False),
    ("Avis de vacance d'un emploi d'expert de haut niveau", "Avis", False),
    ("Documents et publications", "Autre", False),
    ("Décision n° 2026-6575 AN du 27 novembre 2026", "Décision", False),
    ("Décret du 25 novembre 2026 portant dissolution de l'association Siratouna", "Décret", False),
    ("Arrêté du 24 novembre 2026 modifiant l'arrêté du 20 mars 2026 portant habilitation de la Fédération", "Arrêté", False),
    ("Décision n° 2026-C-59 portant approbation du transfert d'une branche d'activité du portefeuille d'une société", "Décision", False),
    ("Arrêté du 16 novembre 2026 modifiant la liste des spécialités pharmaceutiques remboursables aux assurés sociaux", "Arrêté", False),
    ("Arrêté du 24 novembre 2026 relatif aux conditions de prise en charge de spécialités pharmaceutiques", "Arrêté", False),
    ("Décision du 24 novembre 2026 relative à l'abrogation de tarifs forfaitaires de responsabilité", "Décision", False),
    ("Arrêté du 23 novembre 2026 modifiant l'arrêté fixant la liste des marchandises dont les pharmaciens peuvent faire le commerce", "Arrêté", True),
    ("Avis relatif à l'extension d'un avenant à la convention collective nationale de la transformation des grains", "Avis", False),
    ("Arrêté du 30 juillet 2026 modifiant l'arrêté portant création de la spécialité « Equipier polyvalent du commerce » de certificat d'aptitude professionnelle", "Arrêté", False),
    ("Arrêté du 20 novembre 2026 portant création de l'option Agritourisme du certificat de spécialisation agricole", "Arrêté", False),
    ("Arrêté du 27 novembre 2026 fixant les listes des établissements participant aux études nationales de coûts", "Arrêté", False),
    ("Avis n° 11 relatif à la réouverture de certains quotas et/ou sous-quotas de pêche pour l'année 2026", "Avis", False),
    ("LOI n° 2026-1085 du 26 novembre 2026 autorisant l'approbation de l'accord entre la France et Antigua-et-Barbuda relatif aux services aériens", "Loi", False),
    ("LOI autorisant l'approbation de la convention en vue d'éviter les doubles impositions", "Loi", True),
    ("Décret n° 2026-1101 relatif aux qualifications des personnels chargés de l'encadrement des enfants au sein des micro-crèches", "Décret", True),
    ("Arrêté du 25 novembre 2026 portant extension d'un accord conclu dans le cadre de la convention collective du BTP de Guyane", "Arrêté", True),
    ("Arrêté du 18 novembre 2026 portant fixation du plafond de la sécurité sociale pour l'année 2027", "Arrêté", True),
    ("LOI n° 2026-1097 du 27 novembre 2026 visant à lutter contre la vie chère", "Loi", True),
    ("Arrêté du 27 novembre 2026 portant extension d'un avenant à la convention collective nationale", "Arrêté", True),
])
def test_regles(titre, nature, garde):
    assert filtrer_france(titre, nature)[0] is garde


def test_rectificatif_et_categorie():
    assert est_rectificatif("Arrêté du 15 septembre 2026 relatif au port de Cherbourg (rectificatif)")
    assert not est_rectificatif("Décret relatif aux micro-crèches")
    assert normaliser_categorie("écarté") == "ECARTE"
    assert normaliser_categorie("entreprises") == "ENTREPRISES"
    assert normaliser_categorie("AUTRE") is None


# ---------- Lecture des réponses de l'IA ----------

def test_extraire_json():
    assert extraire_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extraire_json('<think>bla</think> Voici : {"a": 2} fin') == {"a": 2}


def test_nettoyer_analyse_corrige_et_controle():
    brut = {
        "type_texte": "Décret", "titre_court": "Micro-crèches : nouvelles qualifications",
        "en_bref": "Le décret change les diplômes exigés.", "date_entree_vigueur": None,
        "concerne": {"tailles": ["tpe", "PME", "géant"], "secteurs": ["Petite enfance"]},
        "visees": [{"profil": "micro-crèches", "code_naf": "8891A"}, {"profil": "x", "code_naf": "faux"}],
        "ce_qui_change": ["a", "b", "c", "d"], "opportunite": {"note": 14, "outil": "logiciel RH"},
        "hashtags": ["#PetiteEnfance", "Social", "#InventéParIA"],
        "echeances": [{"date": "2027-09-01", "description": "fin de la période transitoire"},
                      {"date": "pas une date", "description": "x"}],
    }
    a = nettoyer_analyse(brut, "2026-11-28")
    assert a["date_entree_vigueur"] == "2026-11-29" and a["date_estimee"]   # lendemain de la publication
    assert a["concerne"]["tailles"] == ["TPE", "PME"]
    assert a["visees"][0]["code_naf"] == "88.91A" and a["visees"][1]["code_naf"] is None
    assert len(a["ce_qui_change"]) == 3
    assert a["opportunite"]["note"] == 10
    assert a["hashtags"] == ["#PetiteEnfance", "#Social"]                  # hashtag inventé supprimé
    assert [e["date"] for e in a["echeances"]] == ["2027-09-01"]


def test_premiere_echeance_fixe_la_date():
    brut = {"date_entree_vigueur": "2027-07-01",
            "echeances": [{"date": "2027-01-01", "description": "articles 3 à 5 applicables"}]}
    a = nettoyer_analyse(brut, "2026-11-28")
    assert a["date_entree_vigueur"] == "2027-01-01"
    assert [e["date"] for e in a["echeances"]] == ["2027-07-01"]


def test_controle_des_chiffres():
    from analyste import controler_chiffres
    source = "Le salaire minimum est fixé à 12,51 euros, soit 1 897,35 euros par mois, à compter du 1er décembre 2026."
    a = {"titre_court": "SMIC à 12,51 €", "en_bref": "Le SMIC passe à 1 897,35 € par mois.",
         "ce_qui_change": ["Le SMIC est de 12,51 €.", "Hausse de 3,2 % inventée."],
         "problemes": ["Coût pour 2026."], "solutions": ["Mettre à jour la paie."],
         "opportunite": {"outil": "logiciel", "note": 5, "justification": "pour 40 % des PME"}}
    c, bloquants = controler_chiffres(a, source)
    assert bloquants == []
    assert c["ce_qui_change"] == ["Le SMIC est de 12,51 €."]     # phrase au chiffre inventé supprimée
    assert c["opportunite"]["justification"] == ""
    _, bloquants = controler_chiffres({**a, "en_bref": "Le SMIC passe à 13 €."}, source)
    assert bloquants                                               # résumé faux -> nouvelle analyse


def test_pastille():
    j = dt.date(2026, 11, 28)
    assert pastille("2026-11-01", j) == "🔴"   # déjà en vigueur
    assert pastille("2027-01-15", j) == "🔴"   # < 3 mois
    assert pastille("2027-06-01", j) == "🟠"
    assert pastille("2028-06-01", j) == "🟢"


# ---------- Exemples d'entreprises : zéro invention ----------

FAUSSE_REPONSE_REGISTRE = {"results": [
    {"siren": "111111111", "nom_complet": "CRECHE DES LILAS", "etat_administratif": "A",
     "siege": {"libelle_commune": "NANTES", "etat_administratif": "A"}},
    {"siren": "222222222", "nom_complet": "SOCIETE FERMEE", "etat_administratif": "C",
     "siege": {"libelle_commune": "LYON", "etat_administratif": "F"}},
    {"siren": "333333333", "nom_complet": "GRAND GROUPE PETITE ENFANCE", "etat_administratif": "A",
     "nature_juridique": "5710", "siege": {"libelle_commune": "PARIS", "etat_administratif": "A"}},
    {"siren": "444444444", "nom_complet": "ASSOCIATION DES PARENTS", "etat_administratif": "A",
     "nature_juridique": "9220", "siege": {"libelle_commune": "LILLE", "etat_administratif": "A"}},
    {"siren": "555555555", "nom_complet": "JEAN DUPONT", "etat_administratif": "A",
     "nature_juridique": "1000", "siege": {"libelle_commune": "LYON", "etat_administratif": "A"}},
]}


def test_exemples_recopies_tels_quels_et_actifs(monkeypatch):
    monkeypatch.setattr(ent, "_get", lambda url, params, **kw: FAUSSE_REPONSE_REGISTRE)
    monkeypatch.setattr(ent.time, "sleep", lambda s: None)
    exemples, bruts = ent.exemples_france([{"code_naf": "88.91A"}], ["TPE", "GE"])
    noms = [e["nom"] for e in exemples]
    assert "SOCIETE FERMEE" not in noms                       # entreprise fermée exclue
    assert "ASSOCIATION DES PARENTS" not in noms              # association exclue
    assert "JEAN DUPONT" not in noms                          # entrepreneur individuel (personne privée) exclu
    assert set(noms) <= {"CRECHE DES LILAS", "GRAND GROUPE PETITE ENFANCE"}
    assert ent.verifier_exemples(exemples, bruts) == []      # chaque nom figure dans la réponse
    assert exemples[0]["lien"].startswith("https://annuaire-entreprises.data.gouv.fr/entreprise/")


def test_filtres_mot_et_departement_toujours_transmis(monkeypatch):
    appels = []
    monkeypatch.setattr(ent, "_get", lambda url, params, **kw: appels.append(dict(params)) or {"results": []})
    monkeypatch.setattr(ent.time, "sleep", lambda s: None)
    ex, _ = ent.exemples_france([{"code_naf": "10.51C", "mot": "fromagerie", "departements": "2A,2B"}], ["TPE", "GE"])
    assert ex == [] and appels                               # filtres jamais abandonnés, pas de Wikidata
    assert all(p.get("q") == "fromagerie" and p.get("departement") == "2A,2B" for p in appels)


def test_code_fourre_tout_ignore(monkeypatch):
    appels = []
    monkeypatch.setattr(ent, "_get", lambda url, params, **kw: appels.append(params) or {"results": []})
    monkeypatch.setattr(ent.time, "sleep", lambda s: None)
    ex, _ = ent.exemples_france([{"code_naf": "94.99Z"}, {"code_naf": "84.11Z"}], ["PME"])
    assert ex == [] and appels == []          # aucune recherche, donc « Aucun exemple vérifié »


def test_verification_detecte_un_nom_invente():
    bruts = [{"source": "registre_fr", "reponse": FAUSSE_REPONSE_REGISTRE}]
    faux = [{"nom": "BOULANGERIE INVENTEE", "identifiant": "999999999"},
            {"nom": "CRECHE DES LILAS (modifié)", "identifiant": "111111111"}]
    assert ent.verifier_exemples(faux, bruts) == ["BOULANGERIE INVENTEE", "CRECHE DES LILAS (modifié)"]


def test_aucun_resultat_donne_aucun_exemple(monkeypatch):
    monkeypatch.setattr(ent, "_get", lambda url, params, **kw: {"results": []})
    monkeypatch.setattr(ent.time, "sleep", lambda s: None)
    exemples, _ = ent.exemples_france([{"code_naf": "99.99Z"}], ["PME"])
    assert exemples == []                                   # -> « Aucun exemple vérifié »


def test_base_enregistree_garde_la_preuve(tmp_path, monkeypatch):
    """Test automatique demandé : chaque nom stocké/affiché figure dans la réponse brute stockée."""
    monkeypatch.setattr(ent, "_get", lambda url, params, **kw: FAUSSE_REPONSE_REGISTRE)
    monkeypatch.setattr(ent.time, "sleep", lambda s: None)
    con = db.connecter(tmp_path / "t.db")
    db.ajouter_texte(con, id_="FR:X", territoire="FR", source_id="X", titre="t", nature="Décret",
                     date_publication="2026-11-28", lien="l", statut="a_analyser")
    ex, bruts = ent.exemples_france([{"code_naf": "88.91A"}], ["PME"])
    db.maj_texte(con, "FR:X", exemples_json=ex, registre_brut_json=bruts, statut="analyse")
    for l in con.execute("SELECT exemples_json, registre_brut_json FROM textes"):
        assert ent.verifier_exemples(json.loads(l[0]), json.loads(l[1])) == []


# ---------- Secours entre modèles et file d'attente ----------

def _client(tmp_path, monkeypatch, comportement):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    con = db.connecter(tmp_path / "ia.db")
    cfg = {"taches": {"tri": [{"fournisseur": "groq", "modele": "A", "rpm": 6000},
                              {"fournisseur": "gemini", "modele": "B", "rpm": 6000}]},
           "limites_texte": {"tri": 100}}
    c = ClientIA(con, "FR", config=cfg, verbeux=False)
    monkeypatch.setattr(c, "_appeler", lambda f, m, s, u: comportement(m))
    return c, con


def test_secours_si_quota_atteint(tmp_path, monkeypatch):
    def comp(m):
        if m == "A":
            raise _Quota429(7200)
        return '{"categorie": "CLIENTS"}'
    c, con = _client(tmp_path, monkeypatch, comp)
    rep, modele = c.demander_json("tri", "s", "u")
    assert rep["categorie"] == "CLIENTS" and modele == "gemini:B"
    assert db.quota_epuise(con, "groq", "A")
    lignes = {(r["modele"], r["reussis"], r["echecs"]) for r in db.bilan_appels_ia(con)}
    assert ("A", 0, 1) in lignes and ("B", 1, 0) in lignes


def test_tous_quotas_epuises(tmp_path, monkeypatch):
    def comp(m):
        raise _Quota429(7200)
    c, _ = _client(tmp_path, monkeypatch, comp)
    with pytest.raises(QuotaEpuise):
        c.demander_json("tri", "s", "u")
