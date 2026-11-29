# Reprise Parcimonia — catalogue MCP réel — 2 novembre 2026

**Suivi du message d'erreur :** [diagnostics MCP corrigés dans un candidat local](REPRISE_MCP_DIAGNOSTICS_2026-11-02.md).
L'installation active n'a pas été remplacée ; les empreintes ci-dessous sont
celles de la capture historique, avant ce correctif du dépôt.

## Livraison

`mcp_catalog.import_mcp_tool_responses` importe des réponses JSON-RPC complètes
avec les identifiants attendus. Le contrôle est strict sur le type et la valeur
des identifiants ; les erreurs, enveloppes ambiguës, doublons et dépassements
de budget sont refusés. Les octets bruts des réponses et les octets canoniques
des résultats extraits ont des empreintes séparées. Aucun client réseau ajouté.

La CLI existante propose `--response-ids '[2]'`. Son mode historique par résultats
reste compatible. [Contrat et commandes](../docs/MCP_CATALOG.md).

Fichiers de code : `src/tiberium_ai/mcp_catalog.py`,
`examples/import_mcp_catalog.py`, `tests/test_mcp_response_import.py`.
Les 46 nouveaux cas portent notamment sur les identifiants, les enveloppes,
la provenance, les quotas et la CLI sans écrasement.

## Capture et appel natif : deux preuves distinctes

Le plugin local installé `parcimonia-local/0.4.1` expose trois outils. Un processus
stdio isolé a reçu seulement `initialize`, `notifications/initialized` et
`tools/list`. Aucun `tools/call` ne lui a été adressé. La réponse effectivement
reçue a été importée par l'API et par la CLI, avec des rapports identiques.

Les six fichiers Python du plugin installé ont les mêmes empreintes que ceux du
dépôt, avant/après la capture. C'est une observation des sources présentes, pas
une authentification de la distribution ou du code chargé par le runtime natif.
Le processus isolé ne sert pas de preuve de disponibilité dans Codex.

Séparément, la surface MCP de ce chat a exposé puis exécuté
`parcimonia_local_context` : une fixture de 13 octets a été proposée ; un texte
modifié conservant son ancien hash a été refusé. Le résultat valide reste
`auto_act_allowed=false`, `requires_agent_review=true`, `model_calls=0`.
Le cache dérivé est en mémoire, pas une persistance de texte source. Le premier
appel exploratoire utilisait une mauvaise empreinte et a également été refusé ;
les deux artefacts ci-dessous concernent les cas contrôlés ultérieurs.

## Revue de l'outil

La lecture de `server.py`, `_vendor/context_selection.py` et
`_vendor/mcp_runtime.py` montre que le handler de contexte valide les empreintes
avant le classement. Les chemins sont des identifiants fournis ; ce handler ne
les ouvre pas. Le classement lexical n'est pas une probabilité de pertinence.
Le module conserve un cache dérivé borné et ne lance pas le texte fourni.

Cette revue est `reviewed_not_host_attested`. Elle ne vaut ni sandbox OS, ni
preuve générale d'absence d'effets, ni liaison cryptographique aux fichiers
effectivement chargés par la session native. Aucune attestation n'est générée.

Les facettes du catalogue importé restent toutes `unknown`. Une évaluation
stricte du contexte reste sans candidat admissible, même avec les empreintes
de descripteurs observées. Aucune route ou autorisation d'appel n'est activée.

## Vérifications et artefacts

Python 3.13.5, pytest 9.0.3. Preuves sous `runs/mcp-real-catalog-20261102/`,
ignoré par Git ; aucun de ces rapports privés n'est publié.

- `targeted.xml` : **138 réussites** (catalogue, réponses RPC, profils, sélection).
- `requests.jsonl`, `stdout.jsonl`, `initialize-response.json`,
  `tools-list-response.json` : capture exacte du processus stdio.
- `import.json`, `import-cli.json`, `cli-check.json` : les deux imports identiques.
- `native-context-success.json`, `native-context-hash-rejection.json` : réponses
  réellement obtenues par les outils natifs de cette conversation.
- `tool-review.json` : empreintes avant/après, surfaces de preuve distinctes,
  évaluation stricte et limites de la revue.
- `full-suite.xml` : **4 262 réussites, 6 skips et 34 sous-tests réussis**, zéro
  échec ou erreur. Exécution depuis la racine avec Shotcut en tête du PATH du
  processus de test seulement ; les limites de la reprise média restent valables.
- Syntaxe analysée avec le profil Python 3.10, liens relatifs et espaces finaux
  contrôlés ; `git diff --check` passe. Cela ne prouve pas une exécution sous 3.10.

Deux lancements CLI de qualification ont été corrigés avant le succès final :
conversion automatique de la date par PowerShell, puis absence de PYTHONPATH
dans un processus séparé. Le lancement réussi transmet la chaîne de date
directement par une liste d'arguments et définit explicitement le chemin Python.

## Suite

Préparer le corpus indépendant de tâches et de fichiers utiles avant de modifier
le sélecteur : labels tenus à part, omissions et fraîcheur mesurées, baseline
déterministe et un seul candidat, coût jusqu'au résultat vérifié. La revue d'un
outil n'ouvre pas l'exécution automatique ni la publication.

Coordination : reçu `1b23d2f290f45d5cfe7060f31f7d1763`, propriétaire
`01a19d17-641e-7492-b1ea-41322917cf26`. Consulter la libération effective avant
reprise et acquérir un nouveau reçu.
