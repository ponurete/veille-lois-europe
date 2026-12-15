"""
Mise en forme des messages Telegram (HTML), strictement identique pour tous les territoires.
La partie détaillée est dans un bloc de citation dépliable (<blockquote expandable>).
Limite Telegram : 4 096 caractères de texte visible -> raccourcissement intelligent si besoin.
"""

from __future__ import annotations

import datetime as dt
import html
import re

from analyste import LIBELLES_TAILLES, pastille
from analyste.portee import libelle_portee

LIMITE = 4096
MENTION_IA = "⚙️ <i>Analyse générée par IA — vérifier le texte officiel avant toute décision.</i>"
DRAPEAUX = {"FR": "🇫🇷 France", "EU": "🇪🇺 Union européenne", "UK": "🇬🇧 Royaume-Uni", "DE": "🇩🇪 Allemagne",
            "ES": "🇪🇸 Espagne", "IT": "🇮🇹 Italie", "NL": "🇳🇱 Pays-Bas", "PL": "🇵🇱 Pologne", "CH": "🇨🇭 Suisse"}


def e(texte) -> str:
    return html.escape(str(texte or ""), quote=False)


def date_fr(iso: str) -> str:
    return dt.date.fromisoformat(iso).strftime("%d/%m/%Y")


def longueur_visible(message_html: str) -> int:
    """Nombre de caractères tel que Telegram le compte (balises retirées, entités décodées)."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", message_html)))


def _ville(ex: dict) -> str:
    v = (ex.get("ville") or ex.get("pays") or "").strip()
    return v.title() if v.isupper() else v


def message_alerte(texte: dict, analyse: dict, exemples: list[dict], *, aujourd_hui: dt.date | None = None,
                   prefixe_pays: str | None = None, afficher_pays: bool = False, nomenclature: str = "NAF") -> str:
    """texte : ligne de la base (titre, categorie, lien…) ; analyse : JSON de l'Agent Analyste."""
    a = analyse
    c = a["concerne"]
    reglages = {"exemples": 4, "listes": 5, "ce_qui_change": 3}

    def construire() -> str:
        titre = a["titre_court"] or texte["titre"]
        badge = "👥 Clients" if texte.get("categorie") == "CLIENTS" else "🚨 Entreprises"
        ligne1 = f"{badge} · {pastille(a['date_entree_vigueur'], aujourd_hui)} <b>[{e(a['type_texte'])}] {e(titre)}</b>"
        if prefixe_pays:
            ligne1 = f"{e(prefixe_pays)} · {ligne1}"
        haut = [ligne1, f"📌 <b>En bref :</b> {e(a['en_bref'])}"]
        vig = date_fr(a["date_entree_vigueur"])
        if a.get("regle_date"):
            vig += f" ({e(a['regle_date'])})"
        elif a.get("date_estimee"):
            vig += " (lendemain de la publication)"
        haut.append(f"📅 <b>En vigueur :</b> {vig}")
        for ech in a["echeances"][:3]:
            haut.append(f"   • {date_fr(ech['date'])} : {e(ech['description'])}")
        if a.get("portee") is not None:          # textes de l'UE : tous les pays, ou seulement certains
            haut.append(f"🌍 <b>Portée :</b> {e(libelle_portee(a['portee']))}")
        tailles = ", ".join(LIBELLES_TAILLES[t] for t in c["tailles"]) or "toutes tailles"
        secteurs = ", ".join(c["secteurs"])
        if texte["categorie"] == "CLIENTS":
            clients = f"clients : {e(c['clients'])} → " if c.get("clients") else ""
            haut.append(f"🏢 <b>Concerne :</b> {clients}entreprises : "
                        f"{e(c.get('entreprises_indirectes') or secteurs)} ({tailles})")
        else:
            haut.append(f"🏢 <b>Concerne :</b> {tailles}" + (f" — {e(secteurs)}" if secteurs else ""))

        detail = []
        for v in a["visees"]:
            if v.get("code_naf") and v.get("libelle_naf"):
                if nomenclature == "NAF":
                    code = f" — NAF {e(v['code_naf'])} « {e(v['libelle_naf'])} »"
                else:   # code européen à 4 chiffres (le libellé NAF détaillé pourrait être trop étroit)
                    code = f" — code {nomenclature} {e(v['code_naf'][:5])}"
            else:
                code = ""
            detail.append(f"🎯 <b>Visées en particulier :</b> {e(v['profil'])}{code}")
        ex = exemples[:reglages["exemples"]]
        if ex:
            src = " (source : Wikidata)" if any(x.get("source") == "wikidata" for x in ex) else ""
            def lieu(x):
                ville, pays = _ville(x), (x.get("pays") or "").strip()
                if afficher_pays and pays and pays.lower() != ville.lower():
                    return f"{ville}, {pays}" if ville else pays
                return ville or pays
            liens = ", ".join(f'<a href="{e(x["lien"])}">{e(x["nom"])}</a> ({e(lieu(x))})' for x in ex)
            detail.append(f"🏭 <b>Exemples réels :</b> {liens}{src}")
        else:
            detail.append("🏭 <b>Exemples réels :</b> Aucun exemple vérifié")
        if a["ce_qui_change"]:
            detail.append("🔧 <b>Ce qui change :</b> " + e(" ".join(a["ce_qui_change"][:reglages["ce_qui_change"]])))
        if a["problemes"]:
            detail.append("⚠️ <b>Problèmes créés :</b> " + e(" ; ".join(a["problemes"][:reglages["listes"]])))
        if a["solutions"]:
            detail.append("✅ <b>Solutions :</b> " + e(" ; ".join(a["solutions"][:reglages["listes"]])))
        o = a["opportunite"]
        if o["outil"]:
            just = f" — {e(o['justification'])}" if o["justification"] else ""
            detail.append(f"💡 <b>Opportunité ({o['note']}/10) :</b> {e(o['outil'])}{just}")

        bas = []
        if a["hashtags"]:
            bas.append(" ".join(a["hashtags"]))
        bas.append(MENTION_IA)
        return "\n".join(haut) + "\n<blockquote expandable>" + "\n".join(detail) + "</blockquote>\n" + "\n".join(bas)

    msg = construire()
    # Raccourcissement progressif : on enlève d'abord le moins important
    for etape in ("listes", "exemples", "ce_qui_change", "listes"):
        if longueur_visible(msg) <= LIMITE:
            break
        reglages[etape] = max(1, reglages[etape] - (2 if etape == "listes" else 1))
        msg = construire()
    if longueur_visible(msg) > LIMITE:      # ultime sécurité
        a = {**a, "en_bref": a["en_bref"][:300], "problemes": a["problemes"][:1], "solutions": a["solutions"][:1]}
        msg = construire()
    return msg


def boutons_alerte(texte: dict, url_fiche: str | None = None) -> list[tuple[str, str]]:
    boutons = [("📜 Texte officiel", texte["lien"])]
    if url_fiche:                                   # activé à la phase 5 (tableau de bord)
        boutons.append(("📊 Fiche complète", url_fiche))
    return boutons


def message_rappel(jours_avant: int, analyse: dict, titre: str, *, aujourd_hui: dt.date | None = None,
                   prefixe_pays: str | None = None) -> str:
    aujourd_hui = aujourd_hui or dt.date.today()
    date_ev = dt.date.fromisoformat(analyse["date_entree_vigueur"])
    restants = (date_ev - aujourd_hui).days
    ligne1 = (f"⏰ <b>J-{jours_avant}</b> · {pastille(analyse['date_entree_vigueur'], aujourd_hui)} "
              f"<b>[{e(analyse['type_texte'])}] {e(analyse['titre_court'] or titre)}</b>")
    if prefixe_pays:
        ligne1 = f"{e(prefixe_pays)} · {ligne1}"
    return f"{ligne1}\n📅 En vigueur le {date_ev:%d/%m/%Y} (dans {restants} jour{'s' if restants > 1 else ''})"


def message_rectificatif(explication: str, extrait: str) -> str:
    lignes = ["✏️ <b>Rectificatif publié au journal officiel</b>", e(explication)]
    if extrait:
        lignes.append(f"<blockquote expandable>{e(extrait[:1500])}</blockquote>")
    lignes.append(MENTION_IA)
    return "\n".join(lignes)


def message_test(territoire: str, sujet: str) -> str:
    return (f"✅ <b>Test</b> — {e(DRAPEAUX.get(territoire, territoire))} · {e(sujet)}\n"
            "Le bot est bien installé et peut publier ici.")
