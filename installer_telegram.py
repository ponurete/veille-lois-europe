"""
INSTALLATION TELEGRAM — à lancer une fois (et à relancer quand vous ajoutez un groupe).

Ce que vous avez fait avant : créer le groupe (nom contenant le territoire, ex. « 🇫🇷 France »), activer les
« Sujets », ajouter le bot comme administrateur (« Gérer les sujets »), écrire un message dans le groupe,
et appuyer sur « Démarrer » dans la conversation privée avec le bot.

Ce que fait ce script :
  1. détecte les groupes où se trouve le bot (grâce à vos messages) ;
  2. reconnaît le territoire d'après le nom du groupe ;
  3. vérifie que le bot est administrateur avec le droit « Gérer les sujets » ;
  4. crée les 3 sujets (Alertes entreprises, Lois clients, Rappels) s'ils n'existent pas déjà ;
  5. enregistre tous les identifiants dans config/telegram.json ;
  6. envoie un message de test dans chaque sujet, et un en privé.
"""

import sys

from dotenv import load_dotenv

from publieur import SUJETS, charger_config, enregistrer_config, territoire_du_nom
from publieur.format import DRAPEAUX, message_test
from publieur.telegram import ClientTelegram, ErreurTelegram

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def main() -> int:
    load_dotenv()
    try:
        tg = ClientTelegram()
        moi = tg.appeler("getMe")
    except ErreurTelegram as ex:
        print(f"❌ {ex}\n   Vérifiez TELEGRAM_BOT_TOKEN dans le fichier .env.")
        return 1
    print(f"🤖 Bot connecté : @{moi['username']}")

    cfg = charger_config()
    mises_a_jour = tg.appeler("getUpdates", allowed_updates=["message", "my_chat_member"], timeout=0)

    groupes, prives = {}, {}
    for u in mises_a_jour:
        for cle in ("message", "my_chat_member"):
            chat = (u.get(cle) or {}).get("chat")
            if not chat:
                continue
            if chat["type"] in ("group", "supergroup"):
                cible = (u.get(cle) or {}).get("migrate_to_chat_id") or chat["id"]
                groupes[cible] = chat.get("title", "")
            elif chat["type"] == "private":
                prives[chat["id"]] = chat.get("first_name", "")
    # Groupes déjà connus : on les revérifie aussi
    for t in cfg["territoires"].values():
        groupes.setdefault(t["chat_id"], t.get("titre", ""))

    if prives:
        cfg["admin_chat_id"] = list(prives)[-1]
        print(f"👤 Conversation privée trouvée (alertes de panne envoyées à {list(prives.values())[-1]}).")
    elif not cfg.get("admin_chat_id"):
        print("⚠️  Aucune conversation privée : ouvrez votre bot dans Telegram et appuyez sur « Démarrer ».")

    if not groupes:
        print("❌ Aucun groupe détecté. Ajoutez le bot au groupe, puis écrivez un message dans le groupe, "
              "et relancez ce script (dans les 24 h qui suivent le message).")
        return 1

    # Infos à jour de chaque groupe ; les groupes avec Sujets (« supergroupes ») d'abord
    infos = []
    for chat_id, titre in groupes.items():
        try:
            infos.append(tg.appeler("getChat", chat_id=chat_id))
        except ErreurTelegram as ex:
            print(f"⚠️  Groupe « {titre} » inaccessible ({ex}) : ignoré.")
    infos.sort(key=lambda c: not c.get("is_forum"))

    erreurs, traites = 0, set()
    for chat in infos:
        titre = chat.get("title", "")
        terr = territoire_du_nom(titre)
        if not terr:
            print(f"⚠️  Groupe « {titre} » : territoire non reconnu dans le nom (ex. « France »). Ignoré.")
            continue
        if terr in traites:
            continue        # ancienne version du même groupe (avant activation des Sujets) : ignorée
        traites.add(terr)
        print(f"\n📍 « {titre} » → {DRAPEAUX.get(terr, terr)}")
        if not chat.get("is_forum"):
            print("   ❌ Les « Sujets » ne sont pas activés : Paramètres du groupe → Sujets → activer.")
            erreurs += 1
            continue
        membre = tg.appeler("getChatMember", chat_id=chat["id"], user_id=moi["id"])
        if membre.get("status") != "administrator":
            print("   ❌ Le bot n'est pas administrateur du groupe : Administrateurs → ajouter le bot.")
            erreurs += 1
            continue
        if not membre.get("can_manage_topics"):
            print("   ❌ Le bot n'a pas le droit « Gérer les sujets » : modifiez ses droits d'administrateur.")
            erreurs += 1
            continue

        t = cfg["territoires"].get(terr, {})
        if t.get("chat_id") not in (None, chat["id"]):
            print(f"   ⚠️  Un autre groupe était enregistré pour ce territoire : remplacé par celui-ci.")
            t = {}
        sujets = t.get("sujets", {})
        nouveaux = []
        for cle, nom in SUJETS.items():
            if cle in sujets:
                continue
            res = tg.appeler("createForumTopic", chat_id=chat["id"], name=nom)
            sujets[cle] = res["message_thread_id"]
            nouveaux.append(cle)
            print(f"   ➕ Sujet créé : {nom}")
        cfg["territoires"][terr] = {"chat_id": chat["id"], "titre": titre, "sujets": sujets}
        enregistrer_config(cfg)
        if not nouveaux:
            print("   ✅ Déjà installé (aucun message de test renvoyé).")
            continue
        for cle in nouveaux:
            tg.envoyer(chat["id"], message_test(terr, SUJETS[cle]), sujet_id=sujets[cle])
        print("   ✅ Sujets prêts, messages de test envoyés.")

    enregistrer_config(cfg)
    if prives and cfg.get("admin_chat_id") and not cfg.get("admin_teste"):
        cfg["admin_teste"] = True
        enregistrer_config(cfg)
        tg.envoyer(cfg["admin_chat_id"], "✅ <b>Test</b> — vous recevrez ici, et seulement ici, les alertes "
                                         "de panne du logiciel de veille.")
    print(f"\n💾 Configuration enregistrée dans config/telegram.json "
          f"({len(cfg['territoires'])} territoire(s) : {', '.join(cfg['territoires'])}).")
    return 1 if erreurs else 0


if __name__ == "__main__":
    sys.exit(main())
