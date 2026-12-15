"""
Publication des alertes, rappels d'échéance (J-30, J-7) et rectificatifs, pour un territoire.
"""

from __future__ import annotations

import datetime as dt
import json
import re

from analyste import chiffres_inconnus
from commun import db, secteurs
from commun.ia import ClientIA, ErreurIA, QuotaEpuise
from publieur import SUJETS
from publieur.format import (boutons_alerte, message_alerte, message_rappel, message_rectificatif)
from publieur.telegram import ClientTelegram, ErreurTelegram, lien_message

JOURS_RAPPEL = (30, 7)


def planifier_rappels(con, texte_id: str, date_entree_vigueur: str, aujourd_hui: dt.date) -> list[int]:
    """J-30 puis J-7. Rien si le texte est déjà en vigueur ou entre en vigueur dans moins de 7 jours."""
    date_ev = dt.date.fromisoformat(date_entree_vigueur)
    delai = (date_ev - aujourd_hui).days
    prevus = []
    if delai < 7:
        return prevus
    for j in JOURS_RAPPEL:
        if delai > j or (j == 7 and delai == 7):
            con.execute("INSERT OR IGNORE INTO rappels (texte_id, jours_avant, date_prevue) VALUES (?,?,?)",
                        (texte_id, j, (date_ev - dt.timedelta(days=j)).isoformat()))
            prevus.append(j)
    con.commit()
    return prevus


def _message_publie(con, texte_id: str, type_: str = "alerte"):
    return con.execute("SELECT * FROM messages_telegram WHERE texte_id=? AND type=? ORDER BY envoye_le LIMIT 1",
                       (texte_id, type_)).fetchone()


def sujet_de_rubrique(tg: ClientTelegram, groupe: dict, rubrique: str) -> int:
    """Numéro du sujet Telegram de cette rubrique (secteur) ; le crée la première fois qu'il sert.
    Le numéro est mémorisé dans la configuration du groupe (enregistrée par le programme principal)."""
    cle = f"rubrique:{secteurs.cle_valide(rubrique) or 'general'}"
    if cle not in groupe["sujets"]:
        res = tg.appeler("createForumTopic", chat_id=groupe["chat_id"], name=secteurs.nom_rubrique(cle.split(":")[1]))
        groupe["sujets"][cle] = res["message_thread_id"]
    return groupe["sujets"][cle]


def publier_alertes(con, tg: ClientTelegram, groupe: dict, territoire: str, *, prefixe_pays: str | None = None,
                    afficher_pays: bool = False, nomenclature: str = "NAF", aujourd_hui: dt.date | None = None,
                    log=print) -> int:
    aujourd_hui = aujourd_hui or dt.date.today()
    n = 0
    for l in db.textes_par_statut(con, territoire, "analyse"):
        if _message_publie(con, l["id"]):          # déjà envoyé (sécurité anti-doublon)
            db.maj_texte(con, l["id"], statut="publie")
            continue
        analyse = json.loads(l["analyse_json"])
        exemples = json.loads(l["exemples_json"] or "[]")
        try:
            sujet = sujet_de_rubrique(tg, groupe, analyse.get("rubrique") or secteurs.rubrique_par_defaut(analyse))
        except ErreurTelegram as ex:
            log(f"   ⚠️  création du sujet impossible ({ex}) : réessai à la prochaine exécution")
            break
        texte = message_alerte(dict(l), analyse, exemples, aujourd_hui=aujourd_hui, prefixe_pays=prefixe_pays,
                               afficher_pays=afficher_pays, nomenclature=nomenclature)
        try:
            res = tg.envoyer(groupe["chat_id"], texte, sujet_id=sujet, boutons=boutons_alerte(dict(l)))
        except ErreurTelegram as ex:
            log(f"   ⚠️  publication impossible ({ex}) : réessai à la prochaine exécution")
            break
        con.execute("INSERT INTO messages_telegram VALUES (?,?,?,?,?,?)",
                    (l["id"], "alerte", str(groupe["chat_id"]), sujet, res["message_id"], db.maintenant()))
        con.commit()
        planifier_rappels(con, l["id"], analyse["date_entree_vigueur"], aujourd_hui)
        db.maj_texte(con, l["id"], statut="publie")
        n += 1
        log(f"   📤 publié : {analyse['titre_court'][:80]}")
    return n


def envoyer_rappels(con, tg: ClientTelegram, groupe: dict, territoire: str, *, prefixe_pays: str | None = None,
                    aujourd_hui: dt.date | None = None, log=print) -> int:
    aujourd_hui = aujourd_hui or dt.date.today()
    lignes = con.execute(
        """SELECT r.texte_id, r.jours_avant, t.analyse_json, t.titre FROM rappels r JOIN textes t ON t.id = r.texte_id
           WHERE t.territoire=? AND r.envoye=0 AND r.date_prevue<=? ORDER BY r.date_prevue""",
        (territoire, aujourd_hui.isoformat())).fetchall()
    n = 0
    for r in lignes:
        analyse = json.loads(r["analyse_json"])
        if dt.date.fromisoformat(analyse["date_entree_vigueur"]) <= aujourd_hui:
            con.execute("UPDATE rappels SET envoye=2 WHERE texte_id=? AND jours_avant=?", (r["texte_id"], r["jours_avant"]))
            continue                                   # trop tard : le texte est déjà en vigueur
        # Si le J-30 a été manqué et qu'on est déjà à moins de 7 jours, seul le J-7 part
        if r["jours_avant"] == 30 and (dt.date.fromisoformat(analyse["date_entree_vigueur"]) - aujourd_hui).days <= 7:
            con.execute("UPDATE rappels SET envoye=2 WHERE texte_id=? AND jours_avant=30", (r["texte_id"],))
            continue
        origine = _message_publie(con, r["texte_id"])
        boutons = []
        if origine:
            boutons = [("🔗 Voir l'alerte d'origine",
                        lien_message(origine["chat_id"], origine["sujet_id"], origine["message_id"]))]
        texte = message_rappel(r["jours_avant"], analyse, r["titre"], aujourd_hui=aujourd_hui, prefixe_pays=prefixe_pays)
        try:
            res = tg.envoyer(groupe["chat_id"], texte, sujet_id=groupe["sujets"]["rappels"], boutons=boutons)
        except ErreurTelegram as ex:
            log(f"   ⚠️  rappel impossible ({ex}) : réessai plus tard")
            break
        con.execute("UPDATE rappels SET envoye=1 WHERE texte_id=? AND jours_avant=?", (r["texte_id"], r["jours_avant"]))
        con.execute("INSERT INTO messages_telegram VALUES (?,?,?,?,?,?)",
                    (r["texte_id"], f"rappel_J{r['jours_avant']}", str(groupe["chat_id"]),
                     groupe["sujets"]["rappels"], res["message_id"], db.maintenant()))
        con.commit()
        n += 1
        log(f"   ⏰ rappel J-{r['jours_avant']} : {analyse['titre_court'][:70]}")
    con.commit()
    return n


# --- Rectificatifs -----------------------------------------------------------

SYSTEME_RECTIFICATIF = """Un journal officiel publie un rectificatif (une correction) d'un texte déjà paru.
Explique en 2 phrases maximum, en français simple, ce qui a été corrigé et si cela change quelque chose
pour les entreprises. N'écris que des faits présents dans le rectificatif.
Réponds UNIQUEMENT en JSON : {"explication": "..."}"""


def titre_d_origine(titre_rectificatif: str) -> str:
    return re.sub(r"\s*\((rectificatif|erratum)\)\s*$", "", titre_rectificatif, flags=re.I).strip()


def traiter_rectificatifs(con, tg: ClientTelegram, ia: ClientIA, groupe: dict, territoire: str, charger_contenu,
                          trouver_origine=None, log=print) -> int:
    """charger_contenu(ligne) -> (notice, contenu) : fourni par le collecteur du territoire.
    trouver_origine(ligne) -> identifiant du texte corrigé (par défaut : même titre sans « (rectificatif) »)."""
    n = 0
    for l in db.textes_par_statut(con, territoire, "rectificatif"):
        if trouver_origine:
            id_origine = trouver_origine(l)
        else:
            r = con.execute("SELECT id FROM textes WHERE territoire=? AND titre=? AND id<>?",
                            (territoire, titre_d_origine(l["titre"]), l["id"])).fetchone()
            id_origine = r["id"] if r else None
        origine = con.execute(
            """SELECT m.texte_id AS id, m.chat_id, m.sujet_id, m.message_id FROM messages_telegram m
               WHERE m.texte_id=? AND m.type='alerte'""", (id_origine,)).fetchone() if id_origine else None
        if not origine:
            # Le texte corrigé n'a jamais été publié (écarté, ou antérieur au logiciel) : rien à faire
            db.maj_texte(con, l["id"], statut="rectificatif_sans_original")
            continue
        # Texte de la correction : s'il est indisponible à la source (ex. pas encore en HTML), on publie
        # quand même la réponse, avec le lien officiel — jamais de plantage pour un rectificatif
        try:
            _, contenu = charger_contenu(l)
        except Exception as ex:                       # source injoignable, texte absent (404)…
            log(f"   ⚠️  texte du rectificatif indisponible ({str(ex)[:80]}) : publication avec le lien seul")
            contenu = ""
        try:
            explication = ""
            if contenu.strip():
                rep, _ = ia.demander_json("tri", SYSTEME_RECTIFICATIF, f"Titre : {l['titre']}\n\n{contenu[:3000]}")
                explication = str(rep.get("explication") or "").strip()
                if chiffres_inconnus(explication, contenu + " " + l["titre"]):
                    explication = ""
            if not explication:
                explication = ("Le journal officiel a publié une correction de ce texte"
                               + (" (détail ci-dessous)." if contenu.strip() else " : voir le texte officiel."))
            res = tg.envoyer(origine["chat_id"], message_rectificatif(explication, contenu),
                             sujet_id=origine["sujet_id"], repondre_a=origine["message_id"],
                             boutons=[("📜 Texte officiel", l["lien"])])
        except (QuotaEpuise, ErreurIA, ErreurTelegram) as ex:
            log(f"   ⚠️  rectificatif reporté ({str(ex)[:80]})")
            continue
        con.execute("INSERT INTO messages_telegram VALUES (?,?,?,?,?,?)",
                    (l["id"], "rectificatif", origine["chat_id"], origine["sujet_id"], res["message_id"],
                     db.maintenant()))
        con.commit()
        db.maj_texte(con, l["id"], statut="rectificatif_publie")
        n += 1
        log(f"   ✏️  rectificatif publié en réponse à l'alerte d'origine : {l['titre'][:70]}")
    return n
