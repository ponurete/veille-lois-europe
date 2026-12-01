"""Tests de la source de secours DILA (données ouvertes du JO), sans internet."""

import datetime as dt
import io
import tarfile

from collecteur import dila

VERSION = """<?xml version="1.0" encoding="UTF-8"?><TEXTE_VERSION><META><META_COMMUN><ID>JORFTEXT000000000001</ID>
<NATURE>DECRET</NATURE></META_COMMUN><META_SPEC><META_TEXTE_CHRONICLE><NOR>ECOX2600001D</NOR>
<DATE_PUBLI>2026-12-01</DATE_PUBLI></META_TEXTE_CHRONICLE><META_TEXTE_VERSION>
<TITREFULL>Décret n° 2026-1 du 30 novembre 2026 relatif au SMIC</TITREFULL></META_TEXTE_VERSION></META_SPEC></META>
<NOTICE><CONTENU><p>Publics concernés : employeurs.</p></CONTENU></NOTICE></TEXTE_VERSION>"""

ARTICLE = """<?xml version="1.0" encoding="UTF-8"?><ARTICLE><META><META_SPEC><META_ARTICLE><NUM>1</NUM></META_ARTICLE>
</META_SPEC></META><CONTEXTE><TEXTE cid="JORFTEXT000000000001"/></CONTEXTE>
<BLOC_TEXTUEL><CONTENU><p>Le salaire minimum est fixé à 12,51 euros.</p></CONTENU></BLOC_TEXTUEL></ARTICLE>"""


def _archive() -> bytes:
    tampon = io.BytesIO()
    with tarfile.open(fileobj=tampon, mode="w:gz") as tf:
        for nom, contenu in [("x/jorf/global/texte/version/JORF/TEXT/JORFTEXT000000000001.xml", VERSION),
                             ("x/jorf/global/article/JORF/ARTI/JORFARTI000000000002.xml", ARTICLE)]:
            data = contenu.encode()
            info = tarfile.TarInfo(nom)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return tampon.getvalue()


def test_lecture_archive_dila():
    t = dila.lire_archive(_archive())["JORFTEXT000000000001"]
    assert t["titre"] == "Décret n° 2026-1 du 30 novembre 2026 relatif au SMIC"
    assert t["nature"] == "Décret" and t["date_publication"] == dt.date(2026, 12, 1)
    assert t["nor"] == "ECOX2600001D" and "employeurs" in t["notice"]
    assert t["contenu"] == "Article 1 : Le salaire minimum est fixé à 12,51 euros."
    assert t["lien"] == "https://www.legifrance.gouv.fr/jorf/id/JORFTEXT000000000001"


def test_bascule_automatique_si_piste_refuse(monkeypatch):
    from collecteur.france import ErreurLegifrance
    from territoires import France

    class PisteEnPanne:
        def derniers_numeros(self, combien):
            raise ErreurLegifrance("PISTE refuse les identifiants")

    fr = France(log=lambda *_: None)
    fr._legi = PisteEnPanne()
    monkeypatch.setattr(fr._secours, "textes", lambda: dila.lire_archive(_archive()))
    textes = fr.nouveaux_textes()
    assert [t["source_id"] for t in textes] == ["JORFTEXT000000000001"]
    assert textes[0]["contenu"].startswith("Article 1")            # texte intégral déjà fourni
    assert fr.texte_complet("JORFTEXT000000000001")["nor"] == "ECOX2600001D"   # plus aucun appel à PISTE
