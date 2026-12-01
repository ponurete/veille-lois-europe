"""Tests de la portée géographique des textes de l'UE (tous les pays ou seulement certains)."""

import datetime as dt

from analyste.portee import libelle_portee, portee_ue
from publieur.format import message_alerte


def test_reglement_tous_les_etats():
    t = "Article 3. Le présent règlement est obligatoire dans tous ses éléments et directement applicable dans tout État membre."
    assert portee_ue(t) == []


def test_decision_adressee_a_un_pays():
    t = ("Article 1. La République italienne est autorisée à appliquer une mesure dérogatoire… "
         "Article 3. La République italienne est destinataire de la présente décision.")
    assert portee_ue(t) == ["Italie"]


def test_decision_adressee_a_plusieurs_pays():
    t = "Le Royaume d’Espagne et la République portugaise sont destinataires de la présente décision."
    assert portee_ue(t) == ["Espagne", "Portugal"]


def test_directive_tous_les_etats():
    assert portee_ue("Les États membres sont destinataires de la présente directive.") == []


def test_proposition_ia_verifiee():
    t = "Mesures de gestion de la pêche dans les eaux de la Grèce et de Chypre."
    assert portee_ue(t, ["Grèce", "Chypre", "Narnia", "Malte"]) == ["Chypre", "Grèce"] or \
        portee_ue(t, ["Grèce", "Chypre", "Narnia", "Malte"]) == ["Grèce", "Chypre"]
    # Malte n'est pas cité dans le texte, Narnia n'est pas un État membre : refusés


def test_irlande_du_nord_n_est_pas_l_irlande():
    assert portee_ue("Mesures concernant l’Irlande du Nord.", ["Irlande"]) == []


def test_affichage():
    assert libelle_portee([]) == "les 27 États membres de l'UE"
    assert libelle_portee(["Italie"]) == "uniquement Italie"
    a = {"type_texte": "Décision d'exécution", "titre_court": "t", "en_bref": "b", "date_entree_vigueur": "2027-06-01",
         "date_estimee": False, "echeances": [], "portee": ["Italie"],
         "concerne": {"tailles": [], "secteurs": [], "clients": None, "entreprises_indirectes": None}, "visees": [],
         "ce_qui_change": [], "problemes": [], "solutions": [], "opportunite": {"outil": "", "note": 0, "justification": ""},
         "hashtags": []}
    m = message_alerte({"titre": "t", "categorie": "ENTREPRISES", "lien": "l"}, a, [], aujourd_hui=dt.date(2026, 12, 1))
    assert "🌍 <b>Portée :</b> uniquement Italie" in m
    a2 = {**a}
    del a2["portee"]
    assert "Portée" not in message_alerte({"titre": "t", "categorie": "ENTREPRISES", "lien": "l"}, a2, [],
                                          aujourd_hui=dt.date(2026, 12, 1))   # France, R-U… : pas de ligne
