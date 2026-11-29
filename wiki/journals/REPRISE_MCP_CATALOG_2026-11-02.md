# Reprise Parcimonia — catalogue MCP et axes — 2 novembre 2026

**Suite effectuée :** l'environnement média a été qualifié avec les exécutables
Shotcut déjà installés. La suite complète passe dans cet environnement ; voir
[la reprise média](REPRISE_NATIVE_MEDIA_2026-11-02.md). Les échecs ci-dessous
sont conservés comme résultats historiques de la première campagne.

## Livraison locale

- Importeur `src/tiberium_ai/mcp_catalog.py`, exemple CLI
  `examples/import_mcp_catalog.py`, fixture `examples/fixtures/mcp_tools_list.json`.
- `tests/test_mcp_catalog.py` : 64 cas. Capture bornée, pagination, rejets JSON,
  changements d'empreinte, métadonnées non fiables, absence d'I/O par l'API,
  CLI sans écrasement et réutilisation du filtrage existant.
- Contrat et décision : [MCP_CATALOG.md](../docs/MCP_CATALOG.md).
- Six axes, liens primaires et anomalie native :
  [AXES_ET_LIENS_2026-11-02.md](../docs/AXES_ET_LIENS_2026-11-02.md).
- `ROADMAP.md` et `docs/INTEGRATIONS.md` raccordés à ces documents.

Les captures sont des données non fiables, pas des instructions. Les facettes
des profils restent inconnues ; aucune attestation ni autorisation d'appel
n'est ajoutée. Les empreintes de descripteurs ne figent pas le code serveur.
Aucun serveur connecté ou outil MCP importé exécuté ; aucun modèle lancé.

## Vérifications et preuves

Python 3.13.5, pytest 9.0.3. `PYTHONPATH=C:\TiberiumAI;C:\TiberiumAI\src`.
Les résultats sont sous `runs/mcp-catalog-20261102/` (ignoré par Git).

- `targeted-final.xml` : 92 réussites (importeur, profils et sélection profilée).
- `import.json` : exemple CLI effectivement exécuté, un outil de fixture.
- `full-suite-qualified-env.xml` : 4 179 réussites, 6 skips, 5 échecs, 12 erreurs,
  34 sous-tests réussis ; les échecs et erreurs concernent exclusivement
  `test_asset_native_media_integration.py`. La suite complète n'est pas verte.
- `native-environment.json` : le ffprobe de 2013 est refusé pour sa version ;
  le 9.0.2 dépasse la borne existante de 64 Mio pour l'empreinte d'exécutable.
- `full-suite.xml` conserve une première collecte échouée faute d'import des
  exemples ; `full-suite-run2.xml` conserve la campagne lancée depuis `runs/`,
  dont les chemins relatifs de tests ne convenaient pas. Ne pas confondre ces
  erreurs de lancement avec les résultats obtenus depuis la racine.
- La dernière campagne complète utilisait le dossier WinGet Links en tête du
  PATH du processus uniquement. Aucun PATH global ni binaire partagé modifié.
- `git diff --check`, liens relatifs des nouveaux documents et espaces finaux
  contrôlés. Les hashes des quatre fichiers déjà modifiés au départ sont
  restés identiques entre les contrôles de cette livraison.

Les modifications préexistantes de `CHANGELOG.md`, `asset_cli.py`, `local_chat.py`,
`test_local_chat_regressions.py`, ainsi que `cloud/` et `docs/spikes/` restent
hors de cette livraison. Aucun commit, push, installation globale ou publication.

## Prochaines actions

1. Qualifier une distribution ffprobe compatible avec le contrat actuel, ou
   préparer une évolution bornée de son contrôle d'identité. Garder les échecs
   visibles ; ne pas relâcher les gardes pour obtenir une suite verte.
2. Capturer explicitement un catalogue réel autorisé ; relire un outil et ses
   effets avant de préparer un profil attesté séparément. La chaîne de curseurs
   et l'authenticité des captures restent non vérifiées par le pilote.
3. Préenregistrer une tâche indépendante de recherche de fichiers utiles,
   avec vérité attendue hors du contexte du sélecteur ; comparer les baselines
   existantes jusqu'au résultat vérifié, puis choisir le candidat suivant.

La coordination Odin protège les chemins sans quota de chats. Reçu de cette
livraison : `8635471b7722ef73cb08abbaab747fdb`, propriétaire
`01a19d17-641e-7492-b1ea-41322917cf26`. Vérifier la libération effective dans le
registre avant reprise ; acquérir un nouveau reçu, sans réutiliser l'ancien.
