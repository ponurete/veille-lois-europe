"""Tests du territoire Royaume-Uni (sans internet)."""

from analyste import chiffres_inconnus
from analyste import entreprises as ent
from collecteur import uk
from trieur import filtrer_uk

FLUX = b"""<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><id>http://www.legislation.gov.uk/id/uksi/2026/1261</id><title>The Free Zones (Revocation and Amendment) Order 2026</title>
<updated>2026-12-01T11:49:23Z</updated></entry>
<entry><id>http://www.legislation.gov.uk/id/ssi/2026/400</id><title>The Food (Scotland) Regulations 2026</title>
<updated>2026-11-30T10:00:00Z</updated></entry>
<entry><id>http://www.legislation.gov.uk/wsi/2026/111/pdfs/wsics_20260111_mi_001.pdf</id><title>Correction Slip</title>
<updated>2026-12-01T09:50:11Z</updated></entry>
</feed>"""


def test_lecture_du_flux():
    t = uk.analyser_flux(FLUX)
    assert [x.ref for x in t] == ["uksi/2026/1261", "ssi/2026/400", "wsi/2026/111/correction/wsics_20260111_mi_001pdf"]
    assert t[0].nature == "Règlement (Statutory Instrument)" and t[0].lien == "https://www.legislation.gov.uk/uksi/2026/1261"
    assert t[1].nature == "Règlement écossais — Écosse"
    assert t[2].rectificatif and t[2].ref_origine == "wsi/2026/111"


def test_regles_uk():
    assert not filtrer_uk("The A38 Trunk Road (Temporary Prohibition of Traffic) Order 2026", "Règlement (Statutory Instrument)")[0]
    assert not filtrer_uk("The Cycle Routes (Amendment No. 2) Order (Northern Ireland) 2026", "Règlement d'Irlande du Nord")[0]
    assert not filtrer_uk("The Morgan Offshore Wind Project and Morecambe Offshore Windfarm Transmission Assets Order 2026",
                          "Règlement (Statutory Instrument)")[0]
    assert not filtrer_uk("The Air Navigation (Restriction of Flying) (Stonehenge) (No. 2) Regulations 2026", "Règlement (Statutory Instrument)")[0]
    assert not filtrer_uk("The Exchange Street, Belfast (Abandonment) Order (Northern Ireland) 2026", "Règlement d'Irlande du Nord")[0]
    assert filtrer_uk("The Free Zones (Revocation and Amendment) Order 2026", "Règlement (Statutory Instrument)")[0]
    assert filtrer_uk("The Employment Rights Act 2026 (Commencement No. 3) Regulations 2026", "Règlement (Statutory Instrument)")[0]


def test_chiffres_en_anglais():
    source = "The national minimum wage is £12.21 per hour and the fine is £1,000."
    assert chiffres_inconnus("Le salaire minimum est de 12,21 £ et l'amende de 1 000 £.", source) == set()
    assert chiffres_inconnus("L'amende passe à 2 000 £.", source) == {"2000"}


def test_nettoyage_html():
    from collecteur.france import html_en_texte
    assert html_en_texte("<div>Made&#xD; 1st&nbsp;December</div><p>Art.&nbsp;1 &amp; 2</p>") == "Made 1st December\nArt. 1 & 2"


def test_codes_sic():
    assert ent.codes_sic("56.10A").split(",")[:3] == ["56100", "56101", "56102"]


def test_companies_house_societes_actives_seulement(monkeypatch):
    rep = {"items": [
        {"company_name": "ACME PLC", "company_number": "001", "company_status": "active", "company_type": "plc",
         "registered_office_address": {"locality": "London"}},
        {"company_name": "OLD LTD", "company_number": "002", "company_status": "dissolved", "company_type": "ltd"},
        {"company_name": "12345 LIMITED", "company_number": "003", "company_status": "active", "company_type": "ltd"},
        {"company_name": "A CHARITY", "company_number": "004", "company_status": "active",
         "company_type": "charitable-incorporated-organisation"},
    ]}
    monkeypatch.setattr(ent, "rechercher_ch", lambda *a, **k: {"source": "companies_house", "requete": {}, "reponse": rep})
    ex, bruts = ent.exemples_uk([{"code_naf": "56.10A"}], ["PME"])
    assert [e["nom"] for e in ex] == ["ACME PLC"]
    assert ex[0]["pays"] == "Royaume-Uni" and ex[0]["lien"].endswith("/company/001")
    assert ent.verifier_exemples(ex, ent.alleger_bruts(bruts)) == []
