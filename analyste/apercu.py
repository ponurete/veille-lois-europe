"""Aperçu en texte brut d'une alerte, au format prévu pour Telegram (affichage terminal en phase 2)."""

from __future__ import annotations

import datetime as dt
import json

from analyste import LIBELLES_TAILLES, pastille


def _d(iso: str) -> str:
    return dt.date.fromisoformat(iso).strftime("%d/%m/%Y")


def apercu(ligne) -> str:
    a = json.loads(ligne["analyse_json"])
    exemples = json.loads(ligne["exemples_json"] or "[]")
    c = a["concerne"]
    lignes = [f"{pastille(a['date_entree_vigueur'])} [{a['type_texte']}] {a['titre_court'] or ligne['titre']}",
              f"📌 En bref : {a['en_bref']}"]
    regle = a.get("regle_date") or ("lendemain de la publication" if a["date_estimee"] else None)
    vig = _d(a["date_entree_vigueur"]) + (f" ({regle})" if regle else "")
    lignes.append(f"📅 En vigueur : {vig}")
    for e in a["echeances"]:
        lignes.append(f"   • {_d(e['date'])} : {e['description']}")
    if a.get("portee") is not None:
        from analyste.portee import libelle_portee
        lignes.append(f"🌍 Portée : {libelle_portee(a['portee'])}")
    tailles = ", ".join(LIBELLES_TAILLES[t] for t in c["tailles"]) or "toutes tailles"
    secteurs = ", ".join(c["secteurs"])
    if ligne["categorie"] == "CLIENTS":
        clients = f"clients : {c['clients']} → " if c["clients"] else ""
        lignes.append(f"🏢 Concerne : {clients}entreprises : {c['entreprises_indirectes'] or secteurs} ({tailles})")
    else:
        lignes.append(f"🏢 Concerne : {tailles}" + (f" — {secteurs}" if secteurs else ""))
    lignes.append("▼ (bloc dépliable)")
    for v in a["visees"]:
        code = f" (NAF {v['code_naf']} – {v['libelle_naf']})" if v.get("code_naf") and v.get("libelle_naf") else ""
        lignes.append(f"  🎯 Visées en particulier : {v['profil']}{code}")
    if exemples:
        src = " (source : Wikidata)" if any(e["source"] == "wikidata" for e in exemples) else ""
        lignes.append("  🏭 Exemples réels : " + ", ".join(
            f"{e['nom']} ({(e['ville'] or e['pays']).title()})" for e in exemples) + src)
    else:
        lignes.append("  🏭 Exemples réels : Aucun exemple vérifié")
    lignes.append("  🔧 Ce qui change : " + " ".join(a["ce_qui_change"]))
    lignes.append("  ⚠️ Problèmes créés : " + " ; ".join(a["problemes"]))
    lignes.append("  ✅ Solutions : " + " ; ".join(a["solutions"]))
    o = a["opportunite"]
    lignes.append(f"  💡 Opportunité ({o['note']}/10) : {o['outil']} — {o['justification']}")
    lignes.append(" ".join(a["hashtags"]))
    lignes.append("⚙️ Analyse générée par IA — vérifier le texte officiel avant toute décision.")
    lignes.append(f"[📜 Texte officiel : {ligne['lien']}]")
    return "\n".join(lignes)
