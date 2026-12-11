# memory/ — Project Memory

Le contexte structuré que l'assistant lit au début d'une session, pour ne pas
redécouvrir le projet chaque fois.

## How it loads

Les fichiers racine sont listés dans le bloc `<!-- aidd_project_memory -->` de
`CLAUDE.md`, donc visibles à chaque session. L'assistant lit ceux qui sont pertinents
pour la tâche, pas tous indistinctement. `internal/` et `external/` ne se lisent que
sur demande.

## Files

<!-- files:start -->
- [api.md](api.md)
- [architecture.md](architecture.md)
- [backlog.md](backlog.md)
- [codebase-map.md](codebase-map.md)
- [coding-assertions.md](coding-assertions.md)
- [data.md](data.md)
- [design.md](design.md)
- [ecosystem.md](ecosystem.md)
- [project-brief.md](project-brief.md)
- [testing.md](testing.md)
- [vcs.md](vcs.md)

Read on demand:

- [internal/decisions/0001-adoption-aidd.md](internal/decisions/0001-adoption-aidd.md)
- [internal/decisions/0002-retry-sqlite-connexion.md](internal/decisions/0002-retry-sqlite-connexion.md)
<!-- files:end -->

## Maintaining it

La banque est écrite par l'assistant et corrigée à la main quand le code change. Règles :

- un fichier par préoccupation, court ; une information n'a qu'un seul domicile ;
- capturer le macro et le non-dérivable (décisions, conventions, pièges), pointer vers le
  code plutôt que le recopier ;
- état courant uniquement : pas de brouillon, pas de TODO, pas de numéro de version.

`tests/test_aidd_memory.py` vérifie que le bloc de `CLAUDE.md` et l'index ci-dessus
listent exactement les fichiers présents.

## Subdirectories

- `internal/` : décisions et notes internes (`decisions/` pour les ADR).
- `external/` : références externes, lues uniquement sur demande.
