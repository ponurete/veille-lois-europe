"""
Agent Trieur.
  1) règles simples (gratuites) : éliminent le bruit évident sans consommer d'IA ;
  2) IA : classe chaque texte restant dans UNE catégorie : ENTREPRISES, CLIENTS ou ECARTE.
"""

from __future__ import annotations

from trieur.regles import (est_rectificatif, est_rectificatif_de, est_rectificatif_es,  # noqa: F401
                           filtrer_de, filtrer_es, filtrer_france, filtrer_uk, filtrer_ue)

CATEGORIES = ("ENTREPRISES", "CLIENTS", "ECARTE")

SYSTEME_TRI = """Tu es juriste spécialisé en veille réglementaire pour les entreprises.
On te donne un texte officiel publié au journal officiel. Classe-le dans UNE SEULE catégorie :

- "ENTREPRISES" : le texte impose ou modifie quelque chose pour des entreprises privées
  (obligations, fiscalité, cotisations, droit du travail, conventions collectives, normes techniques,
  sanctions, aides et subventions, marchés publics, conditions d'exercice d'une profession,
  autorisations, prix réglementés, commerce, douane).
- "CLIENTS" : le texte touche surtout les consommateurs ou les ménages (prix, droits des consommateurs,
  fiscalité des ménages, prestations sociales, santé, mobilité, logement, énergie des particuliers…)
  et modifiera donc indirectement la demande adressée aux entreprises.
- "ECARTE" : ni l'un ni l'autre. Exemples : organisation interne de l'administration, statut ou primes
  des fonctionnaires, texte purement local, élections, décisions juridictionnelles sans effet général,
  accords internationaux sans effet économique, textes de procédure parlementaire, sécurité publique
  et défense sans effet sur l'activité économique.

RÈGLE IMPORTANTE : un texte qui ne vise QU'UN SEUL État, UNE SEULE personne ou UNE SEULE organisation nommée
(dissolution d'une association, habilitation, agrément ou autorisation accordés à un organisme précis,
opération d'une société précise, nomination) est "ECARTE", même si cette organisation est une entreprise.
De même pour un texte qui ne vise qu'UN produit ou une liste de produits nommés (médicaments, dispositifs).
Les créations ou modifications de diplômes et de formations (CAP, BTS, brevets, titres) sont "ECARTE",
sauf si le texte change une qualification OBLIGATOIRE pour exercer une activité ou employer du personnel.
Pour être ENTREPRISES ou CLIENTS, le texte doit fixer une règle GÉNÉRALE qui s'applique à toute une
catégorie d'entreprises ou de personnes.

En cas d'hésitation entre ENTREPRISES et CLIENTS, choisis celle qui est la plus directement touchée.
En cas de doute sur l'intérêt du texte pour les entreprises, choisis "ECARTE" : mieux vaut un texte en
moins qu'une alerte inutile.
Réponds UNIQUEMENT en JSON : {"categorie": "ENTREPRISES" | "CLIENTS" | "ECARTE", "raison": "une phrase en français"}"""


def message_tri(titre: str, nature: str, notice: str, contenu: str, limite: int) -> str:
    corps = f"Type : {nature}\nTitre : {titre}\n"
    if notice:
        corps += f"\nNotice officielle :\n{notice}\n"
    if contenu:
        corps += f"\nDébut du texte :\n{contenu}\n"
    return corps[:limite]


def normaliser_categorie(valeur) -> str | None:
    v = str(valeur or "").strip().upper().replace("É", "E")
    return v if v in CATEGORIES else None
