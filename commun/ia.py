"""
Client d'IA gratuit : Groq en priorité, Google Gemini en secours.

- Les modèles sont essayés dans l'ordre défini dans config/ia.json, tâche par tâche.
- Quota épuisé (erreur 429) : le modèle est mis de côté et on passe au suivant.
- Si tous les quotas sont épuisés : exception QuotaEpuise -> le texte reste en file
  d'attente et sera traité à l'exécution suivante (rien n'est perdu, rien n'est facturé).
- Chaque appel est compté par jour et par territoire dans la base.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import time

import requests

from commun import charger_config, db

GROQ_URL = "https://api.groq.com/openai/v1"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"
TIMEOUT = 90


class QuotaEpuise(Exception):
    """Tous les modèles gratuits ont atteint leur limite : réessayer plus tard."""


class ErreurIA(Exception):
    """Aucun modèle n'a pu répondre correctement (panne, réponse illisible…)."""


def extraire_json(texte: str) -> dict:
    """Récupère l'objet JSON d'une réponse, même entouré de texte ou de balises."""
    texte = re.sub(r"<think>.*?</think>", "", texte or "", flags=re.S).strip()
    texte = re.sub(r"^```(?:json)?\s*|\s*```$", "", texte.strip())
    try:
        return json.loads(texte)
    except json.JSONDecodeError:
        debut, fin = texte.find("{"), texte.rfind("}")
        if debut != -1 and fin > debut:
            return json.loads(texte[debut:fin + 1])
        raise


class _Quota429(Exception):
    def __init__(self, attente: float | None):
        self.attente = attente


class ClientIA:
    def __init__(self, con, territoire: str, config: dict | None = None, verbeux: bool = True):
        self.con = con
        self.territoire = territoire
        self.config = config or charger_config("ia.json")
        self.verbeux = verbeux
        self.cles = {
            "groq": os.getenv("GROQ_API_KEY", "").strip(),
            "gemini": os.getenv("GEMINI_API_KEY", "").strip(),
        }
        self._dernier_appel: dict[str, float] = {}
        self._indisponibles: set[str] = set()   # modèles inconnus ou sans clé

    # --- Vérifications au démarrage ---------------------------------------
    def verifier(self) -> list[str]:
        """Vérifie les clés et que les modèles configurés existent encore. Renvoie des messages."""
        msgs = []
        dispo: dict[str, set[str] | None] = {}
        for f, cle in self.cles.items():
            if not cle:
                msgs.append(f"⚠️  Pas de clé {f.upper()} dans .env : ses modèles sont ignorés.")
                dispo[f] = set()
                continue
            try:
                dispo[f] = self._lister_modeles(f)
            except Exception as e:  # liste illisible : on n'exclut rien
                msgs.append(f"⚠️  Impossible de lister les modèles {f} ({e}).")
                dispo[f] = None
        for tache, liste in self.config["taches"].items():
            for m in liste:
                nom = f'{m["fournisseur"]}:{m["modele"]}'
                connus = dispo.get(m["fournisseur"])
                if connus is not None and m["modele"] not in connus:
                    if nom not in self._indisponibles and self.cles.get(m["fournisseur"]):
                        msgs.append(f"⚠️  Modèle introuvable, ignoré : {nom} (à corriger dans config/ia.json)")
                    self._indisponibles.add(nom)
        for tache, liste in self.config["taches"].items():
            ok = [m for m in liste if f'{m["fournisseur"]}:{m["modele"]}' not in self._indisponibles]
            if not ok:
                msgs.append(f"❌ Aucun modèle utilisable pour la tâche « {tache} ».")
        return msgs

    def _lister_modeles(self, fournisseur: str) -> set[str]:
        if fournisseur == "groq":
            r = requests.get(f"{GROQ_URL}/models", timeout=30,
                             headers={"Authorization": f"Bearer {self.cles['groq']}"})
            r.raise_for_status()
            return {m["id"] for m in r.json().get("data", [])}
        r = requests.get(f"{GEMINI_URL}/models", params={"pageSize": 1000}, timeout=30,
                         headers={"x-goog-api-key": self.cles["gemini"]})
        r.raise_for_status()
        return {m["name"].removeprefix("models/") for m in r.json().get("models", [])}

    # --- Appel principal ----------------------------------------------------
    def demander_json(self, tache: str, systeme: str, utilisateur: str) -> tuple[dict, str]:
        """Renvoie (réponse JSON, « fournisseur:modèle » utilisé)."""
        if not self.utilisable(tache):
            raise ErreurIA("Aucune clé d'IA (GROQ_API_KEY / GEMINI_API_KEY) dans le fichier .env.")
        tous_quota = True
        erreurs = []
        for m in self.config["taches"][tache]:
            f, modele = m["fournisseur"], m["modele"]
            nom = f"{f}:{modele}"
            if nom in self._indisponibles or not self.cles.get(f):
                continue
            if db.quota_epuise(self.con, f, modele):
                continue
            for essai in range(2):
                self._respecter_rythme(nom, m.get("rpm", 10))
                try:
                    brut = self._appeler(f, modele, systeme, utilisateur)
                    resultat = extraire_json(brut)
                    if not isinstance(resultat, dict):
                        raise ValueError("la réponse n'est pas un objet JSON")
                    db.compter_appel_ia(self.con, self.territoire, f, modele, tache, ok=True)
                    return resultat, nom
                except _Quota429 as q:
                    db.compter_appel_ia(self.con, self.territoire, f, modele, tache, ok=False)
                    if q.attente is not None and q.attente <= 65 and essai == 0:
                        time.sleep(q.attente + 1)      # limite par minute : on patiente
                        continue
                    attente = q.attente if q.attente else 3600
                    db.marquer_quota_epuise(self.con, f, modele,
                                            dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=attente))
                    self._log(f"   ⏳ quota atteint pour {nom}, je passe au modèle suivant")
                    break
                except Exception as e:
                    tous_quota = False
                    db.compter_appel_ia(self.con, self.territoire, f, modele, tache, ok=False)
                    erreurs.append(f"{nom}: {str(e)[:120]}")
                    self._log(f"   ⚠️  {nom} a échoué ({str(e)[:100]}), j'essaie le suivant")
                    break
        if tous_quota:
            raise QuotaEpuise("Tous les quotas gratuits sont atteints pour la tâche « %s »." % tache)
        raise ErreurIA("Aucun modèle n'a répondu correctement : " + " | ".join(erreurs))

    def utilisable(self, tache: str) -> bool:
        """Au moins un modèle de cette tâche a une clé et existe."""
        return any(self.cles.get(m["fournisseur"]) and f'{m["fournisseur"]}:{m["modele"]}' not in self._indisponibles
                   for m in self.config["taches"][tache])

    def _respecter_rythme(self, nom: str, rpm: int) -> None:
        ecart = 60.0 / max(rpm, 1) + 0.2
        dernier = self._dernier_appel.get(nom, 0)
        attente = dernier + ecart - time.time()
        if attente > 0:
            time.sleep(attente)
        self._dernier_appel[nom] = time.time()

    def _appeler(self, fournisseur: str, modele: str, systeme: str, utilisateur: str) -> str:
        if fournisseur == "groq":
            corps = {
                "model": modele,
                "messages": [{"role": "system", "content": systeme},
                             {"role": "user", "content": utilisateur}],
                "temperature": 0.2,
                "max_completion_tokens": 4000,
                "response_format": {"type": "json_object"},
            }
            if "gpt-oss" in modele:
                corps["reasoning_effort"] = "low"
            if "qwen3" in modele:
                corps["reasoning_effort"] = "none"
            r = requests.post(f"{GROQ_URL}/chat/completions", json=corps, timeout=TIMEOUT,
                              headers={"Authorization": f"Bearer {self.cles['groq']}"})
            self._verifier_reponse(r)
            return r.json()["choices"][0]["message"]["content"]

        corps = {
            "systemInstruction": {"parts": [{"text": systeme}]},
            "contents": [{"role": "user", "parts": [{"text": utilisateur}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
        }
        r = requests.post(f"{GEMINI_URL}/models/{modele}:generateContent", json=corps, timeout=TIMEOUT,
                          headers={"x-goog-api-key": self.cles["gemini"]})
        self._verifier_reponse(r)
        cands = r.json().get("candidates") or []
        if not cands:
            raise ValueError("réponse vide de Gemini")
        return "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))

    @staticmethod
    def _verifier_reponse(r: requests.Response) -> None:
        if r.status_code == 429:
            attente = None
            ra = r.headers.get("retry-after")
            if ra:
                try:
                    attente = float(ra)
                except ValueError:
                    pass
            if attente is None:  # Gemini indique parfois le délai dans le corps : "retryDelay": "37s"
                m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', r.text)
                if m:
                    attente = float(m[1])
            # Quota JOURNALIER épuisé : inutile de réessayer avant plusieurs heures
            if re.search(r"PerDay|per day|\(RPD\)|\(TPD\)", r.text, re.I):
                attente = max(attente or 0, 3 * 3600)
            raise _Quota429(attente)
        if r.status_code >= 400:
            raise RuntimeError(f"erreur {r.status_code} : {r.text[:200]}")

    def _log(self, msg: str) -> None:
        if self.verbeux:
            print(msg)
