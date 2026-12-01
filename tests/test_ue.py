"""Tests du territoire Union européenne (sans internet)."""

import datetime as dt

from analyste import date_relative, nettoyer_analyse
from collecteur import ue
from publieur.format import message_alerte
from trieur import filtrer_ue

FLUX = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>
<item><title>CELEX:32026R2646: Règlement d’exécution (UE) 2026/2646 de la Commission du 23 novembre 2026 modifiant des règlements relatifs au classement de marchandises</title>
<link>https://eur-lex.europa.eu/./legal-content/AUTO/?uri=CELEX:32026R2646</link><pubDate>Mon, 30 Nov 2026 00:00:00 +0100</pubDate></item>
<item><title>CELEX:32026R2202R(02)</title><pubDate>Mon, 30 Nov 2026 00:00:00 +0100</pubDate></item>
<item><title>CELEX:32026L0101: Directive (UE) 2026/101 du Parlement européen et du Conseil relative à X</title><pubDate>Fri, 27 Nov 2026 00:00:00 +0100</pubDate></item>
<item><title>CELEX:22026A02592: Accord entre l’Union européenne et l’Australie</title><pubDate>Fri, 27 Nov 2026 00:00:00 +0100</pubDate></item>
</channel></rss>""".encode()


def test_lecture_du_flux_eurlex():
    actes = ue.analyser_flux(FLUX)
    assert [a.celex for a in actes] == ["32026R2646", "32026R2202R(02)", "32026L0101", "22026A02592"]
    assert [a.nature for a in actes] == ["Règlement d'exécution", "Règlement", "Directive", "Accord"]
    assert actes[0].date_publication == dt.date(2026, 11, 30)
    assert actes[0].lien == "https://eur-lex.europa.eu/legal-content/FR/TXT/?uri=CELEX:32026R2646"


def test_rectificatifs_celex():
    assert ue.est_rectificatif_celex("32026R2202R(02)")
    assert not ue.est_rectificatif_celex("32026R2202")
    assert ue.celex_d_origine("32018L0957R(02)") == "32018L0957"


def test_regles_ue():
    assert filtrer_ue("Règlement d’exécution (UE) 2026/2646 modifiant le classement de marchandises", "Règlement d'exécution")[0]
    assert not filtrer_ue("Accord entre l’Union européenne et l’Australie", "Accord")[0]
    assert not filtrer_ue("Règlement d’exécution concernant l’enregistrement de l’indication géographique Hälsingeostkaka (IGP)",
                          "Règlement d'exécution")[0]
    assert not filtrer_ue("Règlement d’exécution interdisant les opérations de pêche de la raie circulaire", "Règlement d'exécution")[0]
    assert not filtrer_ue("Décision d’exécution du Conseil relative à la mise à disposition de l’assistance financière", "Décision d'exécution")[0]
    assert not filtrer_ue("Décision (UE) du Conseil concernant la signature et l’application provisoire de l’accord avec l'Australie", "Décision")[0]
    assert filtrer_ue("Décision (UE) du Conseil relative à la conclusion de l'accord de libre-échange avec le Chili", "Décision")[0]
    assert not filtrer_ue("Décision d’exécution reportant la date d’expiration de l’approbation de l’indoxacarbe", "Décision d'exécution")[0]
    assert not filtrer_ue("Décision (PESC) 2026/2605 du Conseil modifiant la décision (PESC) 2026/455", "Décision")[0]
    assert not filtrer_ue("Règlement d’exécution (UE) 2026/2616 du Conseil mettant en œuvre le règlement (CE) n° 2580/2001 "
                          "concernant l’adoption de mesures restrictives spécifiques à l’encontre de certaines personnes",
                          "Règlement d'exécution")[0]
    assert not filtrer_ue("Règlement d’exécution modifiant les annexes I et II en ce qui concerne les zones réglementées "
                          "(peste porcine africaine)", "Règlement d'exécution")[0]
    assert not filtrer_ue("Décision d’exécution modifiant l’annexe de la décision d’exécution (UE) 2023/2447 concernant des "
                          "mesures d’urgence relatives aux foyers d’influenza aviaire", "Décision d'exécution")[0]
    assert not filtrer_ue("Règlement d’exécution modifiant les annexes I et II du règlement d’exécution (UE) 2023/594 établissant "
                          "des mesures spéciales de lutte contre la peste porcine africaine", "Règlement d'exécution")[0]
    # Les vrais textes de fond restent
    assert filtrer_ue("Règlement (UE) 2026/2632 du Conseil modifiant le règlement (UE) n° 833/2014 concernant des mesures "
                      "restrictives eu égard aux actions de la Russie", "Règlement")[0]
    assert filtrer_ue("Directive (UE) 2026/2610 modifiant la directive 1999/62/CE (redevances des poids lourds)", "Directive")[0]
    assert filtrer_ue("Décision d’exécution ne renouvelant pas l’approbation de la médétomidine", "Décision d'exécution")[0]


def test_date_relative_ue():
    assert date_relative("Le présent règlement entre en vigueur le vingtième jour suivant celui de sa publication",
                         "2026-11-30") == ("2026-12-20", "20 jours après la publication")
    a = nettoyer_analyse({"date_entree_vigueur": None}, "2026-11-30", contenu="", delai_defaut=20,
                         libelle_defaut="20 jours après la publication")
    assert a["date_entree_vigueur"] == "2026-12-20" and a["date_estimee"]


def test_extrait_garde_la_fin():
    contenu = "TITRE " + "considérant " * 3000 + "A ADOPTÉ LE PRÉSENT RÈGLEMENT\nArticle 1 " + "x " * 5000 + \
              "Le présent règlement entre en vigueur le vingtième jour suivant celui de sa publication."
    e = ue.extrait_pour_ia(contenu, 6000)
    assert len(e) <= 6100 and e.startswith("TITRE") and "A ADOPTÉ" in e and e.endswith("de sa publication.")


def test_pays_affiche_pour_l_ue():
    a = {"type_texte": "Règlement", "titre_court": "t", "en_bref": "b", "date_entree_vigueur": "2027-06-01",
         "date_estimee": False, "echeances": [], "concerne": {"tailles": [], "secteurs": [], "clients": None,
         "entreprises_indirectes": None}, "visees": [], "ce_qui_change": [], "problemes": [], "solutions": [],
         "opportunite": {"outil": "", "note": 0, "justification": ""}, "hashtags": []}
    ex = [{"nom": "SOCIETE A", "ville": "LYON", "pays": "France", "lien": "https://x", "source": "registre_fr"},
          {"nom": "Firma B", "ville": "Munich", "pays": "Allemagne", "lien": "https://y", "source": "wikidata"}]
    m = message_alerte({"titre": "t", "categorie": "ENTREPRISES", "lien": "l"}, a, ex, afficher_pays=True,
                       aujourd_hui=dt.date(2026, 11, 30))
    assert "(Lyon, France)" in m and "(Munich, Allemagne)" in m and "(source : Wikidata)" in m
