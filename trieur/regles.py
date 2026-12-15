"""
Règles simples (sans IA) pour éliminer le bruit évident du Journal officiel français.
Chaque règle = un motif recherché dans le titre + la raison affichée.
Ajoutez une ligne ici si un type de texte inutile passe encore.
"""

from __future__ import annotations

import re

REGLES_EXCLUSION_FR: list[tuple[str, str]] = [
    # Mesures nominatives
    (r"\bnominations?\b", "nomination"),
    (r"délégation de signature", "délégation de signature"),
    (r"portant affectation|maintien en détachement|\bdétachement\b|radiation des cadres|"
     r"mise à la retraite|admission à la retraite|titularisation|réintégration|"
     r"cessation de fonctions|fin de fonctions|intégration dans le corps|tableau d'avancement|"
     r"liste d'aptitude|portant promotion|promotions? (au|dans le) grade|mise en disponibilité|"
     r"placement en position",
     "mesure individuelle de carrière"),
    (r"légion d'honneur|ordre national du mérite|\bmédailles?\b|décorations?|citation à l'ordre|"
     r"palmes académiques|mérite agricole|arts et (des )?lettres", "décoration"),
    (r"changements? de noms?|accès protégé|naturalisation|réintégration dans la nationalité",
     "mesure individuelle (état civil)"),
    (r"officiers publics ou ministériels", "nomination d'officier public ou ministériel"),
    (r"portant désignation|désignation des candidats|désignation d'une autorité",
     "désignation nominative"),
    (r"renouvellement des membres|portant composition|membres du conseil|"
     r"au conseil d'administration", "composition d'un organisme"),
    # Mesures visant UN organisme nommé
    (r"portant dissolution|\bdissolution d(e l'|e la |u |es |'une? )", "dissolution d'un organisme nommé"),
    (r"\bhabilitation\b", "habilitation d'un organisme nommé"),
    (r"transfert (de|du|d'une (branche|partie)( d'activité)? du) portefeuille|transfert de portefeuille",
     "opération d'une seule société"),
    (r"portant agrément d|portant retrait d'agrément|portant reconnaissance d'utilité publique|"
     r"reconnaissance d'une fondation", "agrément d'un organisme nommé"),
    # Décisions produit par produit (médicaments, dispositifs médicaux) : visent un produit précis
    (r"liste des spécialités pharmaceutiques|spécialités pharmaceutiques (remboursables|agréées|prises en charge)|"
     r"prise en charge de(s)? spécialités?|facturables? en sus|liste des produits et prestations|"
     r"tarifs? forfaitaires? de responsabilité|conditions d'inscription d(u|e la|es)|"
     r"inscription (au|sur la) (remboursement|liste)|radiation de la liste|prix de(s)? spécialités?|"
     r"prix de vente au public|liste des médicaments",
     "décision visant un produit précis (médicament, dispositif)"),
    # Diplômes, certifications et cursus de formation : pas d'obligation pour les entreprises
    (r"certificat d'aptitude professionnelle|\bCAP\b|brevet de technicien|\bBTS\b|baccalauréat|"
     r"certificat de spécialisation|brevet professionnel|mention complémentaire|"
     r"portant création du diplôme|diplôme (d'état|national) d|"
     r"spécialité « [^»]+ » d|portant création de l'option|titres? de formation professionnelle|"
     r"\bétudes (vétérinaires|médicales|de santé|de pharmacie|d'ingénieur)|référentiel de formation|"
     r"certification relative aux compétences|programmes? (d'enseignement|de formation)",
     "diplôme ou formation, pas d'obligation pour les entreprises"),
    # Listes nominatives d'établissements ou d'organismes
    (r"(fixant|portant) (la |les )?listes? des établissements|listes? des organismes (habilités|agréés)",
     "liste nominative d'établissements"),
    # Mesures ponctuelles de très courte durée
    (r"^avis n° ?\d+ relatif à (la (ré)?ouverture|la fermeture)|quotas? (et/ou sous-quotas )?de pêche",
     "mesure ponctuelle (quota de pêche)"),
    # Recrutement de la fonction publique
    (r"\bconcours\b|examen professionnel|avis de vacance|vacance d'(un )?emplois?|\bjury\b|"
     r"\badmis\b", "recrutement de la fonction publique"),
    # Textes locaux / ponctuels
    (r"catastrophe naturelle", "texte local (catastrophe naturelle)"),
    (r"restriction (temporaire )?(de|d'usage de) (la circulation|l'espace aérien|vol)|"
     r"zone réglementée temporaire|interdiction temporaire de survol|espace aérien",
     "texte local ou ponctuel (espace aérien / circulation)"),
    # Contentieux électoral, procédure parlementaire
    (r"^décision n° ?\d{4}-\d+ (an|sen|elec|pdr|ri|ar)\b", "contentieux électoral"),
    # Projets en consultation (non suivis)
    (r"procédure nationale d'opposition|consultation publique|appel à candidatures?|"
     r"appel à manifestation|^avis relatif à l'extension|^avis relatif à l'élargissement|"
     r"avis (relatif à un|d'un) projet", "projet ou consultation, pas un texte définitif"),
]

# Rubriques du sommaire qui ne sont pas des textes juridiques
RUBRIQUES_SANS_INTERET = re.compile(
    r"^(commissions?|documents|informations diverses|rapports au parlement|conférence des présidents|"
    r"office parlementaire|organes? temporaires|ordre du jour|questions|annonces)", re.I)

_REGLES = [(re.compile(m, re.I), r) for m, r in REGLES_EXCLUSION_FR]


def est_rectificatif(titre: str) -> bool:
    return bool(re.search(r"\(rectificatif\)|\brectificatif\b|\berratum\b", titre, re.I))


def filtrer_france(titre: str, nature: str) -> tuple[bool, str]:
    """Renvoie (garder, raison). garder=False -> texte éliminé sans appel à l'IA."""
    t = _apostrophes(titre).strip()
    if nature in ("Autre", "Information", "Rapport", "Liste", "Communiqué") and RUBRIQUES_SANS_INTERET.search(t):
        return False, "rubrique du sommaire, pas un texte juridique"
    if nature in ("Autre", "Information", "Rapport") and not re.search(r"\bdu \d", t):
        return False, "rubrique du sommaire, pas un texte juridique"
    if nature == "Vocabulaire":
        return False, "liste de vocabulaire"
    for motif, raison in _REGLES:
        if motif.search(t):
            return False, raison
    # Accords internationaux : gardés seulement s'ils touchent fiscalité, douane ou commerce
    if _ACCORD_INTERNATIONAL.search(t) and not _ACCORD_ECONOMIQUE.search(t):
        return False, "accord international sans effet économique direct"
    return True, "à examiner par l'IA"


# --- Union européenne ---------------------------------------------------------

NATURES_SUIVIES_UE = ("Règlement", "Directive", "Décision")   # + leurs variantes d'exécution / déléguées

REGLES_EXCLUSION_UE: list[tuple[str, str]] = [
    (r"\bnomm(ant|ation)|portant nomination|désignation d(e|u|es) (membres?|suppléants?)|remplacement d'un membre|"
     r"\bsuppléants?\b", "nomination"),
    (r"enregistrement d(e l'|'une |u nom |e la dénomination)|indication géographique|appellation d'origine|"
     r"spécialité traditionnelle garantie|modification .* cahier des charges d'une dénomination",
     "dénomination d'un seul produit (IGP, AOP…)"),
    (r"interdisant les opérations de pêche|fermeture de la pêche", "mesure ponctuelle de pêche"),
    (r"assistance (macro)?financière|position à prendre au nom de l'union|au nom de l'union européenne au sein|"
     r"prise au nom de l'union", "position ou financement d'État, pas une règle pour les entreprises"),
    (r"règlement intérieur|statut des fonctionnaires|personnel de l'union|budget (rectificatif|général)|"
     r"protection des informations classifiées|règles de sécurité aux fins de la protection",
     "fonctionnement interne des institutions"),
    (r"autorisation de l'union pour (le|la|les) (produit|famille)|génétiquement modifiés?|"
     r"en tant que nouvel aliment|autorisant la mise sur le marché de|renouvellement de l'autorisation de .* en tant qu'additif",
     "autorisation d'un produit précis"),
    (r"^décision .* relative à la conclusion|concernant la signature|signature et (à )?l'application provisoire|"
     r"relative à la signature", "signature ou conclusion d'un accord international"),
    (r"reportant la date d'expiration de l'approbation|prolongeant la période d'approbation|"
     r"prolongation de la période d'approbation", "simple report de délai : rien ne change pour les entreprises"),
    (r"\(pesc\)", "décision de politique étrangère adressée aux États (les obligations des entreprises "
                  "figurent dans le règlement correspondant)"),
    (r"mettant en œuvre (le règlement|l'article) .* (mesures restrictives|terroris)|"
     r"mesures restrictives .* (personnes|entités) .* (liste|annexe)", "ajout ou retrait de noms d'une liste de sanctions"),
    (r"zones? réglementées?|mesures d'urgence|mesures spéciales de lutte contre|foyers? d'influenza|"
     r"peste porcine|fièvre aphteuse|dermatose nodulaire|zones de (protection|surveillance)|"
     r"listes des (pays tiers|territoires ou zones)|régionalisation|en ce qui concerne les (listes|entrées) .* "
     r"(pays tiers|zones)", "mise à jour sanitaire de routine (zones)"),
    (r"apurement (des comptes|de conformité)|exclusion du financement de l'union", "comptes d'un État"),
    (r"\bannulant l'autorisation de\b|retrait de l'autorisation de (la|le) (produit|substance)", "autorisation d'un produit précis"),
]
_REGLES_UE = [(re.compile(m, re.I), r) for m, r in REGLES_EXCLUSION_UE]


def _apostrophes(t: str) -> str:
    return t.replace("’", "'").replace("‘", "'").replace(" ", " ")


def filtrer_ue(titre: str, nature: str) -> tuple[bool, str]:
    titre = _apostrophes(titre)
    if not nature.startswith(NATURES_SUIVIES_UE):
        return False, f"type de texte non suivi ({nature})"
    for motif, raison in _REGLES_UE:
        if motif.search(titre):
            # Les accords sont gardés s'ils touchent directement le commerce, la fiscalité ou la douane
            if raison.startswith("signature") and _ACCORD_ECONOMIQUE.search(titre):
                continue
            return False, raison
    return True, "à examiner par l'IA"


# --- Royaume-Uni ----------------------------------------------------------------

REGLES_EXCLUSION_UK: list[tuple[str, str]] = [
    (r"\b(traffic|road|roads|parking|bus lanes?|cycle routes?|speed limits?|pedestrian|clearway|"
     r"one-way|waiting|loading|motorway|trunk road|footpath|bridleway)\b.*\border\b|"
     r"\(temporary (prohibition|restriction)|temporary (traffic|speed)|prohibition of (driving|traffic|waiting)|"
     r"\b[ABM]\d{1,4}\b.*(order|restriction)", "texte local (circulation routière)"),
    (r"harbour (revision|empowerment)|development consent|offshore wind|windfarm|wind farm|transmission assets|"
     r"generating station|solar (farm|park)|railway order|tramway|light rail|\bdcos?\b|(compulsory purchase)",
     "autorisation d'un seul projet (infrastructure)"),
    (r"\b(school|academy|college|hospital|nhs (trust|foundation)|parish|borough|district|county council|"
     r"electoral|wards?|polling)\b.*\b(order|regulations)\b.*(change|dissolution|establishment|closure|boundar|arrangements)|"
     r"electoral changes|local government boundary|\(electoral arrangements\)", "texte local (organisation publique)"),
    (r"designation of .* (school|area)|\bappointment\b|\bjudicial pensions\b|lord lieutenant", "mesure nominative"),
    (r"restriction of flying|\(abandonment\)|\btaxis \(|\bstopping[- ]up\b|street .*order", "mesure locale ou ponctuelle"),
    (r"statutory guidance|code of practice .* (police|prison)", "orientation administrative, pas une obligation"),
]
_REGLES_UK = [(re.compile(m, re.I), r) for m, r in REGLES_EXCLUSION_UK]


def filtrer_uk(titre: str, nature: str) -> tuple[bool, str]:
    titre = _apostrophes(titre)
    if nature == "Autre":
        return False, "type de texte non suivi"
    for motif, raison in _REGLES_UK:
        if motif.search(titre):
            return False, raison
    return True, "à examiner par l'IA"


# --- Espagne --------------------------------------------------------------------

REGLES_EXCLUSION_ES: list[tuple[str, str]] = [
    (r"concesión directa de (una|la|las|los|diversas|varias)? ?subvenci|se conceden? .* subvenci|"
     r"concesión de (una|la) subvención", "subvention accordée à un organisme précis"),
    (r"convalidación|ordena la publicación del acuerdo|derogación del real decreto-ley",
     "procédure parlementaire (validation d'un décret-loi déjà publié)"),
    (r"estatuto de la agencia|estructura orgánica|se crea el órgano|órgano administrativo|"
     r"se modifica la estructura|relación de puestos de trabajo|delegación de competencias",
     "organisation interne de l'administration"),
    (r"nombra|nombramiento|cese de|toma de posesión|jubilación de|oposiciones|proceso selectivo|"
     r"cuerpo de (funcionarios|letrados)|personal funcionario", "nomination ou fonction publique"),
    (r"acuerdo (internacional|entre el reino de españa)|canje de (notas|cartas)|aplicación provisional del|"
     r"convenio entre el reino de españa|instrumento de ratificación|enmiendas? (al|del) (convenio|acuerdo)",
     "accord international"),
    (r"junta electoral|elecciones|proceso electoral|calendario de días inhábiles|días inhábiles",
     "élections ou calendrier administratif"),
    (r"comisión asesora|comisión interministerial|consejo asesor|observatorio",
     "organe consultatif de l'administration"),
    (r"precios? de venta al público de (las )?labores de tabaco|precios de venta .* tabaco",
     "liste de prix de produits précis (tabac)"),
    (r"planes? de estudios|títulos? (universitarios?|oficiales? de (grado|máster))|verificación de los planes",
     "programme d'études ou diplôme"),
]
_CONVENTION_DE_BRANCHE = re.compile(r"\bsector\b|estatal|general|ámbito|interprofesional|nacional", re.I)
_REGLES_ES = [(re.compile(m, re.I), r) for m, r in REGLES_EXCLUSION_ES]
_ACCORD_ECONOMIQUE_ES = re.compile(r"doble imposición|evasión fiscal|aduan|comercio|inversiones|seguridad social", re.I)


def est_rectificatif_es(titre: str) -> bool:
    return bool(re.match(r"^\s*corrección de errores", titre, re.I))


def filtrer_es(titre: str, nature: str) -> tuple[bool, str]:
    t = _apostrophes(titre)
    if nature.startswith("Autre") and not est_rectificatif_es(t):
        return False, "type de texte non suivi"
    if nature.startswith("Convention collective") and not _CONVENTION_DE_BRANCHE.search(t):
        return False, "convention collective d'une seule entreprise"
    for motif, raison in _REGLES_ES:
        if motif.search(t):
            if raison == "accord international" and _ACCORD_ECONOMIQUE_ES.search(t):
                continue        # conventions fiscales, accords commerciaux : suivis
            return False, raison
    return True, "à examiner par l'IA"


# --- Allemagne ------------------------------------------------------------------

REGLES_EXCLUSION_DE: list[tuple[str, str]] = [
    (r"luftverkehrs-ordnung|flugverfahren|streckenführungen|meldepunkt|flugbeschränkungsgebiet|"
     r"flugsicherung.*festlegung", "procédure de navigation aérienne (routes, points de report)"),
    (r"bekanntmachung der neufassung|neufassung de[rs]", "republication consolidée, aucun changement de fond"),
    (r"zuständigkeitsanpassung|organisationserlass|geschäftsbereich", "organisation interne de l'administration"),
    (r"besoldung|beamt|soldat|richterbesoldung|versorgungsbezüge|laufbahn|dienstrecht|bundeswehr",
     "statut des agents publics"),
    (r"\bwahl(gesetz|ordnung|kreis)|bundestagswahl|wahlprüfung", "élections"),
    (r"ernennung|bestellung de[rs]|verleihung", "mesure nominative"),
    (r"vertragsgesetz|zu dem (abkommen|übereinkommen|vertrag|protokoll)|zustimmungsgesetz",
     "ratification d'un accord international"),
]
_REGLES_DE = [(re.compile(m, re.I), r) for m, r in REGLES_EXCLUSION_DE]


def est_rectificatif_de(titre: str) -> bool:
    return bool(re.match(r"^\s*berichtigung\b", titre, re.I))


def filtrer_de(titre: str, nature: str) -> tuple[bool, str]:
    t = _apostrophes(titre)
    if nature == "Autre" and not est_rectificatif_de(t):
        return False, "type de texte non suivi (annonce, avis…)"
    for motif, raison in _REGLES_DE:
        if motif.search(t):
            # Les accords fiscaux ou commerciaux (ex. conventions contre la double imposition) restent suivis
            if raison.startswith("ratification") and _ACCORD_ECONOMIQUE_DE.search(t):
                continue
            return False, raison
    return True, "à examiner par l'IA"


_ACCORD_ECONOMIQUE_DE = re.compile(r"doppelbesteuerung|steuer|zoll|handel|investition|freihandel|sozialversicherung",
                                   re.I)


_ACCORD_INTERNATIONAL = re.compile(
    r"autorisant (l'approbation|la ratification|l'adhésion)|portant publication (de l'accord|de la convention|"
    r"du protocole|de l'amendement|de l'échange de lettres)", re.I)
_ACCORD_ECONOMIQUE = re.compile(
    r"fisca|impôt|imposition|douan|commerc|libre-échange|investissement|sécurité sociale|"
    r"marchés publics|propriété intellectuelle", re.I)
