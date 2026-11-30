"""
Connexion à l'API officielle des bots Telegram (https://core.telegram.org/bots/api), sans intermédiaire.
- pauses entre deux envois (limites Telegram : ~1 message/s par discussion, 20/min par groupe) ;
- réessais automatiques (erreur 429 « trop de requêtes » : on attend le délai indiqué).
"""

from __future__ import annotations

import os
import time

import requests

API = "https://api.telegram.org/bot{token}/{methode}"
PAUSE_PAR_GROUPE = 3.2      # secondes entre deux messages dans le même groupe (≈ 19/min)
TIMEOUT = 40


class ErreurTelegram(Exception):
    pass


class ClientTelegram:
    def __init__(self, token: str | None = None):
        self.token = (token or os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
        if not self.token:
            raise ErreurTelegram("TELEGRAM_BOT_TOKEN manquant dans .env (ou dans les secrets GitHub).")
        self._dernier_envoi: dict[str, float] = {}

    def appeler(self, methode: str, **params) -> dict | list | bool:
        url = API.format(token=self.token, methode=methode)
        derniere = ""
        for essai in range(1, 6):
            try:
                r = requests.post(url, json=params, timeout=TIMEOUT)
            except requests.RequestException as e:
                derniere = e.__class__.__name__
                time.sleep(3 * essai)
                continue
            try:
                d = r.json()
            except ValueError:
                derniere = f"réponse illisible ({r.status_code})"
                time.sleep(3 * essai)
                continue
            if d.get("ok"):
                return d["result"]
            if r.status_code == 429:
                attente = (d.get("parameters") or {}).get("retry_after", 5)
                time.sleep(attente + 1)
                continue
            if r.status_code >= 500:
                derniere = f"{r.status_code}"
                time.sleep(3 * essai)
                continue
            # Erreur définitive (droits, paramètre…) : on la remonte telle quelle, sans le token
            raise ErreurTelegram(f"{methode} : {d.get('description', r.status_code)}")
        raise ErreurTelegram(f"{methode} : Telegram ne répond pas ({derniere}).")

    def _patienter(self, chat_id) -> None:
        cle = str(chat_id)
        attente = self._dernier_envoi.get(cle, 0) + PAUSE_PAR_GROUPE - time.time()
        if attente > 0:
            time.sleep(attente)
        self._dernier_envoi[cle] = time.time()

    def envoyer(self, chat_id, texte: str, *, sujet_id: int | None = None, boutons: list[tuple[str, str]] | None = None,
                repondre_a: int | None = None) -> dict:
        """Envoie un message HTML, aperçu des liens désactivé, avec des boutons de lien en dessous."""
        self._patienter(chat_id)
        params = {"chat_id": chat_id, "text": texte, "parse_mode": "HTML",
                  "link_preview_options": {"is_disabled": True}}
        if sujet_id:
            params["message_thread_id"] = sujet_id
        if boutons:
            params["reply_markup"] = {"inline_keyboard": [[{"text": t, "url": u} for t, u in boutons]]}
        if repondre_a:
            params["reply_parameters"] = {"message_id": repondre_a, "allow_sending_without_reply": True}
        return self.appeler("sendMessage", **params)


def lien_message(chat_id: int | str, sujet_id: int | None, message_id: int) -> str:
    """Lien qui ouvre un message précis d'un groupe privé (pour le bouton « Voir l'alerte d'origine »)."""
    interne = str(chat_id).removeprefix("-100")
    if sujet_id:
        return f"https://t.me/c/{interne}/{sujet_id}/{message_id}"
    return f"https://t.me/c/{interne}/{message_id}"
