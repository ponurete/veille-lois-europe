"""
Mémoire du logiciel : base SQLite « veille.db » (un simple fichier).

Statuts d'un texte :
  ecarte_regles  -> éliminé par les règles simples (nomination, concours…), jamais envoyé à l'IA
  a_trier        -> en attente de classement par l'IA
  ecarte_ia      -> classé ÉCARTÉ par l'IA (enregistré, jamais publié)
  a_analyser     -> classé ENTREPRISES ou CLIENTS, en attente d'analyse
  analyse        -> analyse complète prête (à publier en phase 3)
  rectificatif   -> correction d'un texte précédent (traitée par le Publieur en phase 3)
  publie         -> publié sur Telegram (phase 3)
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
from pathlib import Path

from commun import RACINE

CHEMIN_DB = Path(os.getenv("VEILLE_DB") or RACINE / "veille.db")   # VEILLE_DB : base d'essai

SCHEMA = """
CREATE TABLE IF NOT EXISTS textes (
    id                  TEXT PRIMARY KEY,      -- ex. FR:JORFTEXT000055159191
    territoire          TEXT NOT NULL,         -- FR, EU, UK…
    source_id           TEXT NOT NULL,
    titre               TEXT NOT NULL,
    nature              TEXT,
    nor                 TEXT,
    date_publication    TEXT,                  -- AAAA-MM-JJ
    lien                TEXT,
    notice              TEXT,
    contenu             TEXT,
    est_rectificatif    INTEGER DEFAULT 0,
    statut              TEXT NOT NULL,
    raison              TEXT,                  -- pourquoi écarté / justification du tri
    categorie           TEXT,                  -- ENTREPRISES / CLIENTS / ECARTE
    analyse_json        TEXT,
    exemples_json       TEXT,                  -- exemples affichés
    registre_brut_json  TEXT,                  -- réponses brutes du registre (preuve)
    modele_tri          TEXT,
    modele_analyse      TEXT,
    cree_le             TEXT NOT NULL,
    maj_le              TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_textes_statut ON textes(territoire, statut);

CREATE TABLE IF NOT EXISTS appels_ia (
    jour        TEXT NOT NULL,
    territoire  TEXT NOT NULL,
    fournisseur TEXT NOT NULL,
    modele      TEXT NOT NULL,
    tache       TEXT NOT NULL,
    reussis     INTEGER DEFAULT 0,
    echecs      INTEGER DEFAULT 0,
    PRIMARY KEY (jour, territoire, fournisseur, modele, tache)
);

CREATE TABLE IF NOT EXISTS quotas_ia (
    fournisseur     TEXT NOT NULL,
    modele          TEXT NOT NULL,
    epuise_jusqua   TEXT NOT NULL,             -- date-heure ISO (UTC)
    PRIMARY KEY (fournisseur, modele)
);

-- État du logiciel (dernière collecte réussie par source, plantages consécutifs…)
CREATE TABLE IF NOT EXISTS etat (
    cle     TEXT PRIMARY KEY,
    valeur  TEXT
);

-- Utilisées à partir de la phase 3
CREATE TABLE IF NOT EXISTS messages_telegram (
    texte_id    TEXT NOT NULL,
    type        TEXT NOT NULL,                 -- alerte / rappel / rectificatif
    chat_id     TEXT NOT NULL,
    sujet_id    INTEGER,
    message_id  INTEGER NOT NULL,
    envoye_le   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rappels (
    texte_id    TEXT NOT NULL,
    jours_avant INTEGER NOT NULL,              -- 30 ou 7
    date_prevue TEXT NOT NULL,
    envoye      INTEGER DEFAULT 0,
    PRIMARY KEY (texte_id, jours_avant)
);
"""


def maintenant() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def connecter(chemin: Path | str | None = None) -> sqlite3.Connection:
    chemin = chemin or CHEMIN_DB
    con = sqlite3.connect(str(chemin))
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def texte_existe(con, id_: str) -> bool:
    return con.execute("SELECT 1 FROM textes WHERE id=?", (id_,)).fetchone() is not None


def ajouter_texte(con, *, id_: str, territoire: str, source_id: str, titre: str, nature: str,
                  date_publication: str, lien: str, statut: str, raison: str | None = None,
                  est_rectificatif: bool = False) -> bool:
    """Ajoute un texte s'il n'a jamais été vu. Renvoie True s'il est nouveau."""
    if texte_existe(con, id_):
        return False
    t = maintenant()
    con.execute(
        """INSERT INTO textes (id, territoire, source_id, titre, nature, date_publication, lien,
                               statut, raison, est_rectificatif, cree_le, maj_le)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (id_, territoire, source_id, titre, nature, date_publication, lien, statut, raison,
         int(est_rectificatif), t, t),
    )
    con.commit()
    return True


def maj_texte(con, id_: str, **champs) -> None:
    for k, v in list(champs.items()):
        if isinstance(v, (dict, list)):
            champs[k] = json.dumps(v, ensure_ascii=False)
    champs["maj_le"] = maintenant()
    cols = ", ".join(f"{k}=?" for k in champs)
    con.execute(f"UPDATE textes SET {cols} WHERE id=?", (*champs.values(), id_))
    con.commit()


def textes_par_statut(con, territoire: str, statut: str) -> list[sqlite3.Row]:
    return con.execute(
        "SELECT * FROM textes WHERE territoire=? AND statut=? ORDER BY date_publication, id",
        (territoire, statut),
    ).fetchall()


def compter_appel_ia(con, territoire: str, fournisseur: str, modele: str, tache: str, ok: bool) -> None:
    jour = dt.date.today().isoformat()
    col = "reussis" if ok else "echecs"
    con.execute(
        f"""INSERT INTO appels_ia (jour, territoire, fournisseur, modele, tache, {col})
            VALUES (?,?,?,?,?,1)
            ON CONFLICT(jour, territoire, fournisseur, modele, tache)
            DO UPDATE SET {col} = {col} + 1""",
        (jour, territoire, fournisseur, modele, tache),
    )
    con.commit()


def bilan_appels_ia(con, jour: str | None = None) -> list[sqlite3.Row]:
    jour = jour or dt.date.today().isoformat()
    return con.execute(
        """SELECT territoire, fournisseur, modele, tache, reussis, echecs FROM appels_ia
           WHERE jour=? ORDER BY territoire, tache, fournisseur, modele""",
        (jour,),
    ).fetchall()


def marquer_quota_epuise(con, fournisseur: str, modele: str, jusqua: dt.datetime) -> None:
    con.execute(
        """INSERT INTO quotas_ia VALUES (?,?,?)
           ON CONFLICT(fournisseur, modele) DO UPDATE SET epuise_jusqua=excluded.epuise_jusqua""",
        (fournisseur, modele, jusqua.astimezone(dt.timezone.utc).isoformat(timespec="seconds")),
    )
    con.commit()


def lire_etat(con, cle: str, defaut: str | None = None) -> str | None:
    r = con.execute("SELECT valeur FROM etat WHERE cle=?", (cle,)).fetchone()
    return r["valeur"] if r else defaut


def ecrire_etat(con, cle: str, valeur) -> None:
    con.execute("INSERT INTO etat VALUES (?,?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur",
                (cle, None if valeur is None else str(valeur)))
    con.commit()


def alleger(con) -> None:
    """Garde la base légère (elle est sauvegardée dans le dépôt à chaque exécution) :
    le texte intégral n'est plus utile une fois le texte écarté ou publié."""
    con.execute("""UPDATE textes SET contenu=NULL, notice=NULL
                   WHERE statut IN ('ecarte_regles','ecarte_ia','publie','rectificatif_publie',
                                    'rectificatif_sans_original') AND contenu IS NOT NULL""")
    # Preuves du registre : on ne garde que l'identifiant et le nom exact (suffisant pour le contrôle)
    from analyste.entreprises import alleger_bruts
    for r in con.execute("SELECT id, registre_brut_json FROM textes WHERE registre_brut_json LIKE '%\"siege\"%'"
                         ).fetchall():
        con.execute("UPDATE textes SET registre_brut_json=? WHERE id=?",
                    (json.dumps(alleger_bruts(json.loads(r["registre_brut_json"])), ensure_ascii=False), r["id"]))
    con.commit()
    con.execute("VACUUM")          # rend au disque la place libérée (sinon le fichier ne rétrécit jamais)


def quota_epuise(con, fournisseur: str, modele: str) -> bool:
    r = con.execute("SELECT epuise_jusqua FROM quotas_ia WHERE fournisseur=? AND modele=?",
                    (fournisseur, modele)).fetchone()
    if not r:
        return False
    return dt.datetime.fromisoformat(r["epuise_jusqua"]) > dt.datetime.now(dt.timezone.utc)
