"""Tests de l'exclusion des secteurs non suivis (agriculture…) et des rubriques par secteur."""

from commun import secteurs


def test_exclusion_par_titre_plusieurs_langues():
    exclus = [
        "Arrêté du 20 novembre 2026 fixant les montants des aides ovines et caprines pour la campagne 2026",
        "Arrêté homologuant le cahier des charges de l'appellation d'origine protégée « Champagne »",
        "Arrêté portant homologation du cahier des charges du label rouge « Viande bovine charolaise »",
        "Arrêté portant extension d'avenants salariaux aux conventions collectives des professions agricoles",
        "Règlement d’exécution interdisant les opérations de pêche de la raie circulaire",
        "The Sea Fish (Marketing Standards) Regulations 2026",
        "The Agriculture (Financial Assistance) Regulations 2026",
        "Verordnung zur Änderung der Pflanzenschutzmittelverordnung",
        "Real Decreto por el que se regula la política agrícola común",
        "Règlement délégué modifiant le règlement sur les plans stratégiques relevant de la politique agricole commune",
    ]
    for t in exclus:
        assert secteurs.exclu_par_titre(t), t


def test_pas_de_faux_positifs():
    gardes = [
        "Décret n° 2026-1082 portant relèvement du salaire minimum de croissance",
        "Loi visant à lutter contre la vie chère dans les provinces et collectivités d'outre-mer",   # « province » ≠ « ovin »
        "Directive (UE) 2026/2610 relative aux redevances des poids lourds",
        "Gesetz zur Durchführung der Cyberresilienz-Verordnung",
        "Règlement délégué relatif aux auxiliaires technologiques pour les jus de fruits",      # agroalimentaire : gardé
        # Cas réels : l'agriculture n'est citée que par le nom d'un code ou d'un ministère
        "Arrêté fixant les modalités de transmission par les entreprises mentionnées au I de l'article L. 230-6 du "
        "code rural et de la pêche maritime des données sur les achats de produits alimentaires",
        "Arrêté portant extension de la convention relative à la prévoyance des personnels enseignants relevant "
        "des ministères de l'éducation nationale et de l'agriculture",
    ]
    for t in gardes:
        assert secteurs.exclu_par_titre(t) is None, t


def test_exclusion_apres_analyse():
    agricole = {"visees": [{"code_naf": "01.45Z"}, {"code_naf": "01.50Z"}], "hashtags": ["#Agriculture"]}
    assert secteurs.exclu_par_analyse(agricole)
    mixte = {"visees": [{"code_naf": "01.45Z"}, {"code_naf": "10.51C"}], "hashtags": ["#Agroalimentaire"]}
    assert secteurs.exclu_par_analyse(mixte) is None       # touche aussi une fromagerie industrielle : gardé
    assert secteurs.exclu_par_analyse({"visees": [], "hashtags": ["#Pêche"]})
    # Biomasse pour l'électricité : profils agricoles, mais secteur énergie aussi -> gardé
    biomasse = {"visees": [{"code_naf": "02.10Z"}], "hashtags": ["#Énergie", "#Agriculture"]}
    assert secteurs.exclu_par_analyse(biomasse) is None


def test_rubriques():
    assert secteurs.rubrique_par_defaut({"visees": [{"code_naf": "62.01Z"}], "hashtags": []}) == "numerique"
    assert secteurs.rubrique_par_defaut({"visees": [{"code_naf": "35.11Z"}], "hashtags": []}) == "energie"
    assert secteurs.rubrique_par_defaut({"visees": [], "hashtags": ["#Fiscalité"]}) == "fiscalite"
    # Un thème transversal (impôts) l'emporte sur le secteur des entreprises visées
    assert secteurs.rubrique_par_defaut({"visees": [{"code_naf": "64.19Z"}], "hashtags": ["#Fiscalité"]}) == "fiscalite"
    assert secteurs.rubrique_par_defaut({"visees": [], "hashtags": []}) == "general"
    assert secteurs.cle_valide("Emploi") == "emploi" and secteurs.cle_valide("agriculture") is None
    cles = [r["cle"] for r in secteurs.rubriques()]
    assert len(cles) == len(set(cles)) and "general" in cles
