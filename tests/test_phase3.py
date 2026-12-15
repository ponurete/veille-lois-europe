"""Tests de la phase 3 (Telegram imité : rien n'est envoyé pour de vrai)."""

import copy
import datetime as dt
import json

import pytest

from commun import db
from publieur import territoire_du_nom
from publieur.format import LIMITE, longueur_visible, message_alerte, message_rappel
from publieur.publication import (envoyer_rappels, planifier_rappels, publier_alertes, titre_d_origine,
                                  traiter_rectificatifs)
from publieur.telegram import lien_message

AUJ = dt.date(2026, 11, 30)


class FauxTelegram:
    def __init__(self):
        self.envois = []
        self.sujets_crees = []

    def envoyer(self, chat_id, texte, *, sujet_id=None, boutons=None, repondre_a=None):
        self.envois.append({"chat_id": chat_id, "texte": texte, "sujet_id": sujet_id, "boutons": boutons,
                            "repondre_a": repondre_a})
        return {"message_id": 100 + len(self.envois)}

    def appeler(self, methode, **params):
        assert methode == "createForumTopic"
        self.sujets_crees.append(params["name"])
        return {"message_thread_id": 500 + len(self.sujets_crees)}


class FausseIA:
    def demander_json(self, tache, systeme, utilisateur):
        return {"explication": "La date du 12 décembre remplace celle du 21 décembre."}, "faux"


_GROUPE = {"chat_id": -1001234567890, "sujets": {"rappels": 13}}
GROUPE = None   # copie neuve pour chaque test : la publication y ajoute les sujets créés


@pytest.fixture(autouse=True)
def _groupe_neuf():
    global GROUPE
    GROUPE = copy.deepcopy(_GROUPE)
    yield


def analyse(date_ev="2027-03-01", **kw):
    a = {"type_texte": "Décret", "titre_court": "SMIC <+1,6 %> & co", "en_bref": "Hausse du SMIC.",
         "date_entree_vigueur": date_ev, "date_estimee": False, "deja_en_vigueur": False, "echeances": [],
         "concerne": {"tailles": ["TPE", "PME"], "secteurs": ["Commerce"], "clients": None,
                      "entreprises_indirectes": None},
         "visees": [{"profil": "boulangeries", "code_naf": "10.71C", "libelle_naf": "Boulangerie et boulangerie-pâtisserie"}],
         "ce_qui_change": ["A.", "B."], "problemes": ["P."], "solutions": ["S."],
         "opportunite": {"outil": "logiciel", "note": 7, "justification": "car."}, "hashtags": ["#Salaires"]}
    a.update(kw)
    return a


def base(tmp_path, statut="analyse", categorie="ENTREPRISES", date_ev="2027-03-01", titre="Décret n° 1 relatif au SMIC"):
    con = db.connecter(tmp_path / "t.db")
    db.ajouter_texte(con, id_="FR:A", territoire="FR", source_id="A", titre=titre, nature="Décret",
                     date_publication="2026-11-28", lien="https://www.legifrance.gouv.fr/jorf/id/A", statut=statut)
    db.maj_texte(con, "FR:A", categorie=categorie, analyse_json=analyse(date_ev),
                 exemples_json=[{"nom": "BOULANGERIE X", "ville": "LYON", "pays": "France",
                                 "lien": "https://annuaire-entreprises.data.gouv.fr/entreprise/1", "source": "registre_fr"}])
    return con


def test_format_alerte_html_et_bloc_depliable():
    m = message_alerte({"titre": "t", "categorie": "ENTREPRISES", "lien": "l"}, analyse(),
                       [{"nom": "A & B", "ville": "PARIS", "lien": "https://x/1", "source": "registre_fr"}], aujourd_hui=AUJ)
    assert m.startswith("🚨 Entreprises · 🟠 <b>[Décret] SMIC &lt;+1,6 %&gt; &amp; co</b>")   # caractères échappés
    assert "<blockquote expandable>🎯 <b>Visées en particulier :</b>" in m
    assert '<a href="https://x/1">A &amp; B</a> (Paris)' in m
    assert m.rstrip().endswith("vérifier le texte officiel avant toute décision.</i>")


def test_raccourcissement_sous_4096():
    long = analyse(problemes=["x" * 900] * 5, solutions=["y" * 900] * 5, en_bref="z" * 600)
    m = message_alerte({"titre": "t", "categorie": "ENTREPRISES", "lien": "l"}, long, [], aujourd_hui=AUJ)
    assert longueur_visible(m) <= LIMITE
    assert "</blockquote>" in m


def test_rappels_planifies_selon_le_delai(tmp_path):
    con = db.connecter(tmp_path / "r.db")
    assert planifier_rappels(con, "a", "2027-03-01", AUJ) == [30, 7]
    assert planifier_rappels(con, "b", "2026-12-20", AUJ) == [7]          # 20 jours : seulement J-7
    assert planifier_rappels(con, "c", "2026-12-03", AUJ) == []           # < 7 jours : pastille rouge suffit
    assert planifier_rappels(con, "d", "2026-11-01", AUJ) == []           # déjà en vigueur


def test_publication_puis_rappel_avec_lien_vers_alerte(tmp_path):
    con, tg = base(tmp_path), FauxTelegram()
    assert publier_alertes(con, tg, GROUPE, "FR", aujourd_hui=AUJ, log=lambda *_: None) == 1
    # Texte sur le SMIC (#Salaires) : le thème emploi l'emporte sur le secteur des boulangeries visées ;
    # le sujet est créé automatiquement la première fois
    assert tg.sujets_crees == ["👥 Emploi, salaires & social"]
    assert tg.envois[0]["sujet_id"] == 501 and GROUPE["sujets"]["rubrique:emploi"] == 501
    assert tg.envois[0]["boutons"] == [("📜 Texte officiel", "https://www.legifrance.gouv.fr/jorf/id/A")]
    assert publier_alertes(con, tg, GROUPE, "FR", aujourd_hui=AUJ, log=lambda *_: None) == 0   # jamais deux fois
    # 30 jours avant le 01/03/2027 = 30/01/2027
    assert envoyer_rappels(con, tg, GROUPE, "FR", aujourd_hui=dt.date(2027, 1, 29), log=lambda *_: None) == 0
    assert envoyer_rappels(con, tg, GROUPE, "FR", aujourd_hui=dt.date(2027, 1, 30), log=lambda *_: None) == 1
    rappel = tg.envois[-1]
    assert rappel["sujet_id"] == 13 and rappel["texte"].startswith("⏰ <b>J-30</b>")
    assert rappel["boutons"] == [("🔗 Voir l'alerte d'origine", "https://t.me/c/1234567890/501/101")]
    assert envoyer_rappels(con, tg, GROUPE, "FR", aujourd_hui=dt.date(2027, 1, 31), log=lambda *_: None) == 0
    assert envoyer_rappels(con, tg, GROUPE, "FR", aujourd_hui=dt.date(2027, 2, 22), log=lambda *_: None) == 1  # J-7


def test_lois_clients_marquees_et_rubrique_choisie_par_l_ia(tmp_path):
    con, tg = base(tmp_path, categorie="CLIENTS"), FauxTelegram()
    a = analyse()
    a["rubrique"] = "emploi"
    db.maj_texte(con, "FR:A", analyse_json=a)
    publier_alertes(con, tg, GROUPE, "FR", aujourd_hui=AUJ, log=lambda *_: None)
    assert tg.sujets_crees == ["👥 Emploi, salaires & social"]
    assert tg.envois[0]["texte"].startswith("👥 Clients · ")
    # Deuxième alerte de la même rubrique : le sujet existe déjà, il n'est pas recréé
    db.ajouter_texte(con, id_="FR:B", territoire="FR", source_id="B", titre="Décret 2", nature="Décret",
                     date_publication="2026-11-28", lien="l", statut="analyse")
    db.maj_texte(con, "FR:B", categorie="ENTREPRISES", analyse_json=a, exemples_json=[])
    publier_alertes(con, tg, GROUPE, "FR", aujourd_hui=AUJ, log=lambda *_: None)
    assert len(tg.sujets_crees) == 1 and tg.envois[1]["sujet_id"] == tg.envois[0]["sujet_id"]


def test_rectificatif_en_reponse_au_message_d_origine(tmp_path):
    con, tg = base(tmp_path), FauxTelegram()
    publier_alertes(con, tg, GROUPE, "FR", aujourd_hui=AUJ, log=lambda *_: None)
    db.ajouter_texte(con, id_="FR:R", territoire="FR", source_id="R", titre="Décret n° 1 relatif au SMIC (rectificatif)",
                     nature="Décret", date_publication="2026-12-01", lien="https://lf/R", statut="rectificatif")
    db.ajouter_texte(con, id_="FR:Z", territoire="FR", source_id="Z", titre="Arrêté inconnu (rectificatif)",
                     nature="Arrêté", date_publication="2026-12-01", lien="https://lf/Z", statut="rectificatif")
    contenu = "Au lieu de : « 21 décembre », lire : « 12 décembre »."
    n = traiter_rectificatifs(con, tg, FausseIA(), GROUPE, "FR", lambda l: ("", contenu), log=lambda *_: None)
    assert n == 1
    r = tg.envois[-1]
    assert r["repondre_a"] == 101 and r["sujet_id"] == 501           # réponse au message d'origine, même sujet
    assert "Rectificatif" in r["texte"]
    statuts = dict(con.execute("SELECT id, statut FROM textes").fetchall())
    assert statuts["FR:Z"] == "rectificatif_sans_original"


def test_rectificatif_sans_texte_disponible_ne_plante_pas(tmp_path):
    """Cas réel du 15/12/2026 : le texte d'un rectificatif de l'UE était introuvable à la source (404)."""
    con, tg = base(tmp_path), FauxTelegram()
    publier_alertes(con, tg, GROUPE, "FR", aujourd_hui=AUJ, log=lambda *_: None)
    db.ajouter_texte(con, id_="FR:R", territoire="FR", source_id="R", titre="Décret n° 1 relatif au SMIC (rectificatif)",
                     nature="Décret", date_publication="2026-12-01", lien="https://lf/R", statut="rectificatif")

    def source_en_panne(ligne):
        raise RuntimeError("http://…/celex/32026R2707R(01) ne répond pas correctement (404).")

    n = traiter_rectificatifs(con, tg, FausseIA(), GROUPE, "FR", source_en_panne, log=lambda *_: None)
    assert n == 1                                            # publié quand même, sans planter
    r = tg.envois[-1]
    assert r["repondre_a"] == 101 and "voir le texte officiel" in r["texte"]
    assert r["boutons"] == [("📜 Texte officiel", "https://lf/R")]


def test_titre_d_origine_et_lien():
    assert titre_d_origine("Arrêté du 15 septembre 2026 relatif au port (rectificatif)") == \
        "Arrêté du 15 septembre 2026 relatif au port"
    assert lien_message(-1001234567890, 5, 42) == "https://t.me/c/1234567890/5/42"


def test_reconnaissance_des_territoires():
    assert territoire_du_nom("🇫🇷 France") == "FR"
    assert territoire_du_nom("Veille — Union européenne") == "EU"
    assert territoire_du_nom("🌍 Reste de l'Europe") == "EUR"
    assert territoire_du_nom("Royaume-Uni 🇬🇧") == "UK"
    assert territoire_du_nom("Mes amis") is None
    assert territoire_du_nom("Francesca") is None


def test_rappel_format():
    m = message_rappel(7, analyse("2026-12-07"), "t", aujourd_hui=AUJ)
    assert m.startswith("⏰ <b>J-7</b> · 🔴") and "En vigueur le 07/12/2026 (dans 7 jours)" in m
