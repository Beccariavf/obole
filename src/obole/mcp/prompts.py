"""Prompts MCP d'Obole (#38) — les routines de la méthode en texte reproductible.

Un prompt est du **texte** : aucun appel LLM, aucun outil nouveau. L'IA cliente
le reçoit comme une consigne et déroule elle-même les outils que le texte cite.
Les routines (revue de la watchlist, analyse d'un nouveau titre, arbitrage entre
deux titres, analyse d'une publication de résultats) appliquent ainsi la même
méthode « droite d'Obole » d'une session à l'autre.

`resume_resultats` fait exception à « aucune lecture de données » : sa consigne
cite la société, ses identifiants et la dernière fiche, et elle est produite par
`services.earnings.build_prompt` — **le même texte** que la route REST, par
construction.

**Cohérence garantie par test.** Tout nom cité entre backticks dans un prompt est
un outil réellement enregistré en mode nominal : on n'y met donc QUE des noms
d'outils. Les termes de méthode (z, σ, écart-type, tier…) s'écrivent en clair,
sans backticks.

Les arguments sont normalisés comme `services.watchlist.normalize_ticker` ; un
ticker vide ou invalide est refusé par une `MCPError` au message lisible (une
exception ordinaire serait masquée en « Internal server error » côté client).
"""

from __future__ import annotations

from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS

from obole.data import yahoo
from obole.services import earnings as earnings_service
from obole.services import watchlist as watchlist_service

# Rappels communs à toutes les routines : la polarité couleur, le sens de z, la
# frontière du mode lecture seule et l'interdiction d'inventer un chiffre.
_CONVENTIONS = """\
Conventions à garder en tête :
- **bleu = bien**, **rouge = mal** (jamais vert/rouge) ;
- **z négatif = le cours est sous la droite** de régression (bon marché selon la
  méthode) ;
- en **mode lecture seule**, les outils d'écriture sont absents de ta surface :
  ne les invente pas et ne cherche pas de contournement ;
- **n'invente jamais un chiffre** : tout nombre cité doit venir d'un outil
  réellement appelé ; si une donnée manque, dis-le."""


def _normalize(raw: object) -> str:
    """Normalise un ticker ou lève une `MCPError` lisible (message préservé)."""
    try:
        return watchlist_service.normalize_ticker(raw)
    except ValueError as exc:
        raise MCPError(code=INVALID_PARAMS, message=str(exc)) from None


def revue_hebdo() -> str:
    """Revue hebdomadaire de la watchlist : changements, marges, thèses et points.

    Calcule la date d'il y a 7 jours, lit les franchissements (`get_changes_since`),
    rafraîchit les titres au cache périmé (`refresh_ticker`), relève les annotations
    récentes (`list_events`), propose une revue (`review_thesis`) pour chaque titre
    qui a un événement et une thèse, puis déroule un classement par marge de
    sécurité, relève **séparément** les marges faibles ou négatives et les cours
    proches de la droite, et termine par une synthèse courte en actions possibles
    — sans décider à la place de l'utilisateur.
    """
    return f"""\
# Revue hebdomadaire de la watchlist

Si tu dois expliquer un libellé, une couleur ou un seuil, appelle d'abord
`get_method_reference` : il donne la grille de lecture de la méthode.

Tu animes la revue hebdomadaire de la watchlist d'Obole. Avance par étapes et
présente des faits : la décision revient à l'utilisateur.

1. **Rafraîchissement et annotations récentes.** Appelle `get_watchlist` pour la
   liste suivie. Avant de conclure sur un titre, appelle `get_stock_analysis` en
   vue résumé et lis la date regression.raw.end (dernière séance en cache) :
   si elle précède la dernière séance ouvrée, appelle `refresh_ticker` sur ce
   titre — jamais en aveugle sur tout l'univers. Pour chaque titre suivi, appelle
   ensuite `list_events` avec kind="stock" et ref=<ticker> ; retiens les
   annotations récentes et cite-les dans la revue.
2. **Changements de la semaine.** Calcule la date d'il y a 7 jours (AAAA-MM-JJ)
   et appelle `get_changes_since` avec cette date. Relève les titres qui portent
   au moins un événement : libellé de z, signe de marge, tendance ou tier.
3. **Revue des thèses qui ont bougé.** Appelle `list_theses` pour connaître les
   titres qui ont une thèse. Pour chaque titre à événement qui y figure, appelle
   `review_thesis` et déroule son prompt : un verdict par point ouvert, argumenté
   par un chiffre cité, puis les gestes proposés.
4. **État des tiers.** Reprends la liste de l'étape 1 : valeurs suivies, tier et
   fenêtre de confiance. Les tiers sont fixés par l'utilisateur : tu les
   rapportes, tu ne les réordonnes pas.
5. **Classement par marge.** Appelle `rank_watchlist` pour obtenir les titres
   triés par marge de sécurité. La marge compare le prix juste au cours (prix
   juste enregistré, sinon prix d'entrée à 12 %/an jusqu'à la droite à 5 ans) :
   elle **ne coïncide pas** avec l'écart à la droite. Repère donc séparément :
   - les marges faibles ou négatives ;
   - les titres dont le cours est proche de la droite (z proche de 0, écart à la
     droite faible).
   Cite la source du prix juste (saved ou regression) et le rendement cible de
   chaque ligne.
6. **Thèses concernées.** Reprends la liste de `list_theses` et appelle
   `get_thesis` seulement sur les titres qui y figurent et qui ressortent du
   classement du jour.
7. **Points ouverts.** Pour chaque action concernée, appelle `list_checkpoints`
   et relève les points non cochés.
8. **Synthèse courte.** Termine par une liste d'actions possibles (relire une
   thèse, cocher un point, approfondir un titre), formulée comme des options.
   Ne tranche pas.

{_CONVENTIONS}
"""


def nouveau_titre(ticker: str) -> str:
    """Analyse d'un nouveau titre : méthode, thèse et proposition de tier.

    Lit l'analyse (`get_stock_analysis`, blocs `market`, `risk_now`, `regression`),
    le graphe compact (`get_price_chart`) et la robustesse de la décote sur plusieurs
    fenêtres (`get_regression_windows`), expose la lecture méthode (z, σ,
    potentiels, tendance, qualité, type d'entreprise), prépare la thèse
    (`write_thesis` puis `save_thesis` après validation), puis propose un tier
    argumenté (1..3). L'ajout en watchlist (`add_to_watchlist`) est proposé,
    jamais imposé.
    """
    clean = _normalize(ticker)
    return f"""\
# Analyse d'un nouveau titre : {clean}

Si tu dois expliquer un libellé, une couleur ou un seuil, appelle d'abord
`get_method_reference` : il donne la grille de lecture de la méthode.

Tu instruis la fiche d'un titre que l'utilisateur envisage d'ajouter. Tu exposes
les faits, tu ne décides pas à sa place.

1. **Analyse.** Appelle `get_stock_analysis` sur {clean} en vue résumé. Relève
   l'identité, les comptes et les avertissements éventuels, puis lis les trois
   blocs : market (multiples actuels, médiane et centile sur 10 ans),
   risk_now (repli et volatilité du moment) et regression (droite brute et
   ajustée, pente, σ, bandes, z).
2. **Graphe compact.** Appelle `get_price_chart` sur {clean} (série brute pour la
   valorisation, ajustée pour la performance) pour décrire le cours, la droite,
   les bandes ±1σ/±2σ et les moyennes mobiles sans charger la fiche complète.
3. **Robustesse de la décote.** Appelle `get_regression_windows` sur {clean} :
   un z stable d'une fenêtre à l'autre signale une décote robuste ; un z qui
   change de signe est un artefact de période, et une confiance 1 − R² élevée
   rend le z fragile.
4. **Lecture méthode.** Commente les chiffres clés, sans les recalculer :
   - z : distance en écarts-types à la droite de régression (un z négatif
     signifie un cours sous la droite) ;
   - écart-type : volatilité, avec sa polarité ;
   - potentiels à 5 et 10 ans ;
   - tendance : moyennes mobiles ;
   - qualité et ROE ;
   - type d'entreprise : industrielle ou financière (le schéma de comptes et la
     fenêtre de régression diffèrent).
5. **Thèse.** Appelle `write_thesis` pour obtenir le prompt de thèse structuré et
   ses données, rédige la thèse, puis propose `save_thesis` si l'outil est
   disponible et si l'utilisateur la valide.
6. **Tier.** Propose un tier (1, 2 ou 3) en l'argumentant à partir des chiffres
   ci-dessus. C'est une proposition : l'utilisateur choisit.
7. **Watchlist.** Si `add_to_watchlist` est disponible, tu peux le proposer avec
   le tier retenu, mais seulement après accord explicite ; ne l'impose jamais.

{_CONVENTIONS}
"""


def arbitrage(ticker_a: str, ticker_b: str) -> str:
    """Arbitrage entre deux titres : analyses, ratio et comparaison des critères.

    Confronte marge, potentiel 5 ans, qualité, tendance et la performance mesurée
    sur une période commune (`measure_between`), puis expose l'arbitrage sans
    conseil personnalisé. Les deux tickers doivent être différents.
    """
    a = _normalize(ticker_a)
    b = _normalize(ticker_b)
    if a == b:
        raise MCPError(
            code=INVALID_PARAMS,
            message="Les deux tickers doivent être différents",
        )
    return f"""\
# Arbitrage entre deux titres : {a} vs {b}

Si tu dois expliquer un libellé, une couleur ou un seuil, appelle d'abord
`get_method_reference` : il donne la grille de lecture de la méthode.

Tu compares deux titres pour éclairer un arbitrage. Tu exposes les faits, tu ne
délivres aucun conseil personnalisé.

1. **Analyses.** Appelle `get_stock_analysis` sur {a} et sur {b} en vue résumé.
2. **Ratio.** Appelle `get_ratio_analysis` avec a = {a} et b = {b} pour situer
   {a} relativement à {b} (distance à la droite, tendance, β, ρ).
3. **Mesure commune.** Appelle `measure_between` sur {a} et sur {b} avec la
   **même période** (mêmes dates de début et de fin) : compare la performance
   total-return, le CAGR et le pire repli sur une base commune, sans mélanger
   deux fenêtres.
4. **Marge.** La marge de sécurité n'est exposée que pour les titres suivis. Si
   les deux titres figurent dans la watchlist (`get_watchlist`), appelle
   `rank_watchlist` et lis leur marge et la source du prix juste. Sinon, dis que
   la marge n'est pas disponible : ne la calcule pas et compare seulement le prix
   juste au cours.
5. **Comparaison.** Confronte, pour les deux titres :
   - la marge de sécurité quand elle est disponible, et la source du prix juste ;
   - le potentiel à 5 ans ;
   - la qualité ;
   - la tendance ;
   - la performance et le repli sur la période commune de `measure_between`.
   Dis explicitement sur quel critère chacun est favorisé.
6. **Conclusion.** Expose l'arbitrage (ce que chaque titre apporte et ce qu'il
   coûte), sans recommandation d'achat. La décision revient à l'utilisateur.

{_CONVENTIONS}
"""


def resume_resultats(ticker: str) -> str:
    """Consigne d'analyse d'une publication de résultats, prête à dérouler.

    Sert **le même texte** que `GET /api/earnings/{ticker}/prompt` : la société
    (nom, secteur, site IR, ISIN, LEI), la dernière et la prochaine échéance, la
    dernière fiche enregistrée (période et extrait, pour dire ce qui a changé).
    L'IA y joue un analyste spécialiste du secteur : la transcription de la
    conférence — servie par le MCP Equibles côté agent, avec repli sur la
    transcription collée ou la page equibles.com — est le matériau principal.
    Le communiqué et la présentation font foi pour les chiffres. La structure
    (synthèse, chiffres clés, pôles, blocs propres au secteur financier ou
    industriel, guidance, Q&A, vigilance) suit le métier, et la règle « sans
    communiqué ni transcription, n'appelle pas `save_earnings_report` » demeure.

    L'IA lit elle-même les documents, rédige la fiche puis la persiste avec
    `save_earnings_report` ; aucun appel LLM n'est fait côté serveur. Si aucun
    site IR n'est enregistré, la consigne demande de le proposer à l'utilisateur
    (saisie humaine dans la fiche).
    """
    clean = _normalize(ticker)
    try:
        return earnings_service.build_prompt(clean)
    except yahoo.TickerNotFound:
        raise MCPError(
            code=INVALID_PARAMS,
            message=f"Ticker introuvable : {clean}",
        ) from None
    except ValueError as exc:
        raise MCPError(code=INVALID_PARAMS, message=str(exc)) from None


def register(server) -> None:
    """Enregistre les prompts (routines de la méthode) sur le serveur MCP."""
    server.prompt(
        description="Revue hebdomadaire de la watchlist : marges, thèses et points ouverts."
    )(revue_hebdo)
    server.prompt(
        description="Analyse d'un nouveau titre : méthode, thèse et proposition de tier."
    )(nouveau_titre)
    server.prompt(
        description="Arbitrage entre deux titres : analyses, ratio et comparaison des critères."
    )(arbitrage)
    server.prompt(
        description=(
            "Analyse de résultats par un analyste du secteur : "
            "transcription MCP Equibles, chiffres, pôles."
        )
    )(resume_resultats)
