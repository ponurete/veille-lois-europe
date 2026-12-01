"""Tests du territoire Allemagne (sans internet)."""

import datetime as dt

from analyste import date_relative
from collecteur import de
from trieur import est_rectificatif_de, filtrer_de

FLUX = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>
<item xmlns:m="http://recht.bund.de/rss/meta"><title>Gesetz zur Durchführung der Verordnung (EU) 2024/2847 (Cyberresilienz)</title>
<link>https://www.recht.bund.de/eli/bund/bgbl-1/2026/355</link><pubDate>2026-11-25</pubDate><m:typ>Gesetz</m:typ>
<m:initiant>Bundesministerium des Innern</m:initiant></item>
<item xmlns:m="http://recht.bund.de/rss/meta"><title>Verordnung zur Änderung von Bußgeldvorschriften der Gefahrstoffverordnung</title>
<link>https://www.recht.bund.de/eli/bund/bgbl-1/2026/351</link><pubDate>2026-11-24</pubDate><m:typ>Verordnung</m:typ></item>
<item xmlns:m="http://recht.bund.de/rss/meta"><title>Alte Verordnung</title>
<link>https://www.recht.bund.de/eli/bund/bgbl-1/2025/400</link><pubDate>2025-11-01</pubDate><m:typ>Verordnung</m:typ></item>
</channel></rss>""".encode()


def test_lecture_du_flux_et_fenetre_recente():
    t = de.analyser_flux(FLUX, depuis=dt.date(2026, 11, 20))
    assert [x.ref for x in t] == ["bgbl-1/2026/355", "bgbl-1/2026/351"]      # le texte de 2025 est ignoré
    assert t[0].nature == "Loi (Gesetz)" and t[1].nature == "Règlement (Verordnung)"
    assert t[0].lien == "https://www.recht.bund.de/eli/bund/bgbl-1/2026/355"


def test_regles_de():
    assert not filtrer_de("Siebenundsechzigste Verordnung zur Änderung der Zweihundertfünfundfünfzigsten "
                          "Durchführungsverordnung zur Luftverkehrs-Ordnung", "Règlement (Verordnung)")[0]
    assert not filtrer_de("Bekanntmachung der Neufassung des Mindestlohngesetzes", "Autre")[0]
    assert not filtrer_de("Gesetz zu dem Übereinkommen vom 16. Dezember 2025 über eine Schadensersatzkommission",
                          "Loi (Gesetz)")[0]
    assert filtrer_de("Gesetz zu dem Abkommen zur Vermeidung der Doppelbesteuerung mit Chile", "Loi (Gesetz)")[0]
    assert filtrer_de("Gesetz zur Änderung des Finanzausgleichsgesetzes 2026 und des Tabaksteuergesetzes", "Loi (Gesetz)")[0]
    assert filtrer_de("Berichtigung der Verordnung zur Neuregelung der Rohrfernleitungsverordnung", "Autre")[0]
    assert est_rectificatif_de("Berichtigung der Verordnung zur Neuregelung der Rohrfernleitungsverordnung")


def test_dates_allemandes():
    assert date_relative("Dieses Gesetz tritt am Tag nach der Verkündung in Kraft.", "2026-11-25") == \
        ("2026-11-26", "lendemain de la publication")
    assert date_relative("Diese Verordnung tritt am ersten Tag des auf die Verkündung folgenden Kalendermonats in Kraft.",
                         "2026-11-25") == ("2026-12-01", "1er jour du mois suivant la publication")
    assert date_relative("Diese Verordnung tritt am ersten Tag des auf die Verkündung folgenden Kalendermonats in Kraft.",
                         "2026-12-30") == ("2027-01-01", "1er jour du mois suivant la publication")


def test_extrait_garde_l_entree_en_vigueur():
    contenu = "Gesetz " + "Artikel x " * 3000 + "Inkrafttreten Dieses Gesetz tritt am Tag nach der Verkündung in Kraft."
    e = de.extrait_pour_ia(contenu, 5000)
    assert len(e) <= 5100 and e.endswith("in Kraft.")
