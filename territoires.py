"""
Description de chaque territoire : sa source, ses règles de tri, sa règle de date par défaut,
sa nomenclature d'activités et son registre d'entreprises. Le reste de la chaîne est commun (pipeline.py).
"""

from __future__ import annotations

import datetime as dt
import re

from analyste.entreprises import exemples_france, exemples_ue, exemples_uk, exemples_wikidata_pays
from analyste.portee import portee_ue
from collecteur import de as bgbl
from collecteur import es as boe
from collecteur.dila import ErreurDILA, SecoursDILA
from collecteur import ue as eurlex
from collecteur import uk as legisuk
from collecteur.france import ClientLegifrance, ErreurLegifrance, choisir_numero
from trieur import (est_rectificatif, est_rectificatif_de, est_rectificatif_es, filtrer_de, filtrer_es,
                    filtrer_france, filtrer_uk, filtrer_ue)


class Territoire:
    code = ""
    nom = ""
    pays = ""                         # pour la consigne d'analyse (« français », « de l'Union européenne »)
    nomenclature = "NAF rév. 2 (France)"
    nomenclature_affichee = "NAF"     # FR : code NAF complet ; ailleurs : code NACE européen (4 chiffres)
    delai_defaut = 1
    libelle_defaut = "lendemain de la publication"
    afficher_pays = False             # afficher le pays de chaque entreprise (textes de l'UE)
    geographie = True                 # filtre par département possible (registre français)
    erreurs_source: tuple = ()

    def nouveaux_textes(self, jour: dt.date | None = None) -> list[dict]:
        """[{source_id, titre, nature, date_publication (date), lien}]"""
        raise NotImplementedError

    def filtrer(self, titre: str, nature: str) -> tuple[bool, str]:
        raise NotImplementedError

    def est_rectificatif(self, source_id: str, titre: str) -> bool:
        raise NotImplementedError

    def texte_complet(self, source_id: str) -> dict:
        """{notice, contenu, nor, titre?}"""
        raise NotImplementedError

    def extrait_pour_ia(self, contenu: str, limite: int) -> str:
        return contenu[:limite]

    def exemples(self, criteres: list[dict], tailles: list[str]) -> tuple[list[dict], list[dict]]:
        raise NotImplementedError

    consigne_analyse = ""              # consigne d'analyse propre au territoire

    def portee(self, contenu: str, brut: dict) -> list[str] | None:
        """Pays concernés à l'intérieur du territoire ([] = tout le territoire ; None = sans objet)."""
        return None

    def date_officielle(self, notice: str, contenu: str) -> str | None:
        """Date d'entrée en vigueur donnée directement par la source officielle, si elle existe."""
        return None

    def origine_du_rectificatif(self, con, ligne) -> str | None:
        """Identifiant (en base) du texte corrigé par ce rectificatif."""
        titre = re.sub(r"\s*\((rectificatif|erratum)\)\s*$", "", ligne["titre"], flags=re.I).strip()
        r = con.execute("SELECT id FROM textes WHERE territoire=? AND titre=? AND id<>?",
                        (self.code, titre, ligne["id"])).fetchone()
        return r["id"] if r else None


class France(Territoire):
    """Source principale : API Légifrance (PISTE). Secours automatique : données ouvertes de la DILA,
    si PISTE refuse la connexion (cela arrive par moments depuis les serveurs de GitHub)."""
    code, nom, pays = "FR", "🇫🇷 France", "français"
    erreurs_source = (ErreurLegifrance, ErreurDILA)

    def __init__(self, log=print):
        self._legi = None
        self._secours = SecoursDILA()
        self._legi_en_panne = False
        self.log = log

    @property
    def legi(self) -> ClientLegifrance:
        if self._legi is None:
            self._legi = ClientLegifrance()
        return self._legi

    def nouveaux_textes(self, jour=None):
        try:
            numeros = self.legi.derniers_numeros(combien=10)
            numero = choisir_numero(numeros, jour) if jour else None
            textes = []
            for n in ([numero] if numero else numeros[:3]):    # sans date : les 3 derniers JO (rattrapage)
                for t in self.legi.textes_du_numero(n):
                    textes.append({"source_id": t.id, "titre": t.titre, "nature": t.nature,
                                   "date_publication": t.date_publication, "lien": t.lien})
            return textes
        except ErreurLegifrance as ex:
            self._legi_en_panne = True
            self.log(f"   ↪️  Légifrance indisponible ({str(ex)[:90]}) : bascule sur les données ouvertes de la DILA")
            return [{"source_id": ident, "titre": t["titre"], "nature": t["nature"],
                     "date_publication": t["date_publication"], "lien": t["lien"],
                     "contenu": t["contenu"], "notice": t["notice"], "nor": t["nor"]}
                    for ident, t in self._secours.textes().items()
                    if jour is None or t["date_publication"] == jour]

    def filtrer(self, titre, nature):
        return filtrer_france(titre, nature)

    def est_rectificatif(self, source_id, titre):
        return est_rectificatif(titre)

    def texte_complet(self, source_id):
        if not self._legi_en_panne:
            try:
                return self.legi.texte_complet(source_id)
            except ErreurLegifrance:
                self._legi_en_panne = True
        t = self._secours.textes().get(source_id)
        if not t:
            raise ErreurDILA(f"{source_id} absent des données ouvertes récentes.")
        return {"notice": t["notice"], "contenu": t["contenu"], "nor": t["nor"], "titre": ""}

    def exemples(self, criteres, tailles):
        return exemples_france(criteres, tailles)


class UnionEuropeenne(Territoire):
    code, nom = "EU", "🇪🇺 Union européenne"
    pays = "de l'Union européenne (applicable dans les 27 États membres)"
    nomenclature = "NACE rév. 2 européenne, sous sa forme détaillée NAF (format NN.NNX)"
    nomenclature_affichee = "NACE"
    delai_defaut = 20                # art. 297 TFUE : 20e jour suivant la publication si l'acte ne dit rien
    libelle_defaut = "20 jours après la publication"
    afficher_pays = True
    geographie = False
    erreurs_source = (eurlex.ErreurEurLex,)

    def nouveaux_textes(self, jour=None):
        return [{"source_id": a.celex, "titre": a.titre or f"Rectificatif CELEX {a.celex}", "nature": a.nature,
                 "date_publication": a.date_publication, "lien": a.lien}
                for a in eurlex.derniers_actes() if jour is None or a.date_publication == jour]

    def filtrer(self, titre, nature):
        return filtrer_ue(titre, nature)

    def est_rectificatif(self, source_id, titre):
        return eurlex.est_rectificatif_celex(source_id)

    def texte_complet(self, source_id):
        return eurlex.texte_complet(source_id)

    def extrait_pour_ia(self, contenu, limite):
        return eurlex.extrait_pour_ia(contenu, limite)

    def exemples(self, criteres, tailles):
        return exemples_ue(criteres, tailles)

    consigne_analyse = (
        "Ajoute la clé \"etats_concernes\" : la liste des États membres de l'UE concernés SI le texte ne "
        "s'applique qu'à certains pays (ex. décision adressée à l'Italie, mesure limitée à certains États), "
        "en noms français courts (ex. [\"Italie\", \"Espagne\"]) ; sinon une liste vide []. "
        "Si le texte ne vise que certains pays, dis-le aussi dans \"en_bref\".")

    def portee(self, contenu, brut):
        return portee_ue(contenu, brut.get("etats_concernes"))

    def origine_du_rectificatif(self, con, ligne):
        return f"EU:{eurlex.celex_d_origine(ligne['source_id'])}"


class RoyaumeUni(Territoire):
    code, nom = "UK", "🇬🇧 Royaume-Uni"
    pays = ("britannique (Royaume-Uni). Si le texte ne s'applique qu'à l'Écosse, au pays de Galles ou à "
            "l'Irlande du Nord, dis-le dans « en_bref » et « concerne »")
    nomenclature = "NACE rév. 2 (équivalent du SIC 2007 britannique), sous sa forme détaillée NAF (format NN.NNX)"
    nomenclature_affichee = "NACE"
    delai_defaut = 0                  # sans précision, une loi britannique s'applique dès son adoption
    libelle_defaut = "date d'adoption (règle britannique par défaut)"
    afficher_pays = False
    geographie = False
    erreurs_source = (legisuk.ErreurLegislationUK,)

    def __init__(self):
        self._rectifs = {}

    def nouveaux_textes(self, jour=None):
        sortie = []
        for t in legisuk.derniers_textes():
            if jour is not None and t.date_publication != jour:
                continue
            if t.rectificatif:
                self._rectifs[t.ref] = t.ref_origine
            sortie.append({"source_id": t.ref, "titre": t.titre, "nature": t.nature,
                           "date_publication": t.date_publication, "lien": t.lien})
        return sortie

    def filtrer(self, titre, nature):
        return filtrer_uk(titre, nature)

    def est_rectificatif(self, source_id, titre):
        return "/correction/" in source_id

    def texte_complet(self, source_id):
        return legisuk.texte_complet(source_id)

    def extrait_pour_ia(self, contenu, limite):
        return legisuk.extrait_pour_ia(contenu, limite)

    def exemples(self, criteres, tailles):
        return exemples_uk(criteres, tailles)

    def origine_du_rectificatif(self, con, ligne):
        return f"UK:{ligne['source_id'].split('/correction/')[0]}"


class Allemagne(Territoire):
    code, nom, pays = "DE", "🇩🇪 Allemagne", "allemand (texte fédéral, applicable dans toute l'Allemagne)"
    nomenclature = "NACE rév. 2 (équivalent du WZ 2008 allemand), sous sa forme détaillée NAF (format NN.NNX)"
    nomenclature_affichee = "NACE"
    delai_defaut = 14                 # art. 82 de la Loi fondamentale : 14e jour suivant la parution
    libelle_defaut = "14 jours après la parution (règle allemande par défaut)"
    geographie = False
    erreurs_source = (bgbl.ErreurBGBl,)

    def nouveaux_textes(self, jour=None):
        return [{"source_id": t.ref, "titre": t.titre, "nature": t.nature, "date_publication": t.date_publication,
                 "lien": t.lien}
                for t in bgbl.derniers_textes() if jour is None or t.date_publication == jour]

    def filtrer(self, titre, nature):
        return filtrer_de(titre, nature)

    def est_rectificatif(self, source_id, titre):
        return est_rectificatif_de(titre)

    def texte_complet(self, source_id):
        return bgbl.texte_complet(source_id)

    def extrait_pour_ia(self, contenu, limite):
        return bgbl.extrait_pour_ia(contenu, limite)

    def exemples(self, criteres, tailles):
        return _exemples_de(criteres, tailles)

    def origine_du_rectificatif(self, con, ligne):
        """« Berichtigung der Verordnung zur … » -> texte publié dont le titre contient « Verordnung zur … »."""
        coeur = re.sub(r"^\s*berichtigung\s+(der|des|zur|zum|von)?\s*", "", ligne["titre"], flags=re.I).strip()
        if len(coeur) < 15:
            return None
        r = con.execute("SELECT id FROM textes WHERE territoire=? AND id<>? AND instr(lower(titre), lower(?)) > 0",
                        (self.code, ligne["id"], coeur[:120])).fetchone()
        return r["id"] if r else None


_exemples_de = exemples_wikidata_pays("DE", "Allemagne")


class Espagne(Territoire):
    code, nom = "ES", "🇪🇸 Espagne"
    pays = ("espagnol. Si le texte vient d'une communauté autonome (Catalogne, Navarre…), il ne s'applique "
            "que dans cette région : dis-le dans « en_bref » et « concerne »")
    nomenclature = "NACE rév. 2 (équivalent du CNAE 2009 espagnol), sous sa forme détaillée NAF (format NN.NNX)"
    nomenclature_affichee = "NACE"
    delai_defaut = 20                 # art. 2.1 du Code civil espagnol : 20 jours après la publication
    libelle_defaut = "20 jours après la publication (règle espagnole par défaut)"
    geographie = False
    erreurs_source = (boe.ErreurBOE,)

    def nouveaux_textes(self, jour=None):
        return [{"source_id": t.ident, "titre": t.titre, "nature": t.nature, "date_publication": t.date_publication,
                 "lien": t.lien}
                for t in boe.derniers_textes() if jour is None or t.date_publication == jour]

    def filtrer(self, titre, nature):
        return filtrer_es(titre, nature)

    def est_rectificatif(self, source_id, titre):
        return est_rectificatif_es(titre)

    def texte_complet(self, source_id):
        return boe.texte_complet(source_id)

    def extrait_pour_ia(self, contenu, limite):
        return boe.extrait_pour_ia(contenu, limite)

    def date_officielle(self, notice, contenu):
        return boe.date_vigueur_officielle(notice)

    def exemples(self, criteres, tailles):
        return _exemples_es(criteres, tailles)

    def origine_du_rectificatif(self, con, ligne):
        """« Corrección de errores del Real Decreto 1044/2026, … » -> texte publié « Real Decreto 1044/2026 »."""
        m = re.search(r"((?:Ley Orgánica|Real Decreto-ley|Real Decreto|Ley Foral|Ley|Decreto|Orden)\s+"
                      r"[A-Z]{0,4}/?\d+/\d{4})", ligne["titre"])
        if not m:
            return None
        r = con.execute("SELECT id FROM textes WHERE territoire=? AND id<>? AND titre LIKE ?",
                        (self.code, ligne["id"], m[1] + "%")).fetchone()
        return r["id"] if r else None


_exemples_es = exemples_wikidata_pays("ES", "Espagne")

TERRITOIRES = {"FR": France, "EU": UnionEuropeenne, "UK": RoyaumeUni, "DE": Allemagne, "ES": Espagne}
