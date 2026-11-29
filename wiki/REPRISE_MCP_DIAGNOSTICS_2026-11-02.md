# Reprise Parcimonia — diagnostic des erreurs MCP — 2 novembre 2026

## Cause du message signalé

Le premier appel de cette conversation fournissait une mauvaise empreinte pour
la fixture `catalogue MCP`. C'était une erreur de l'appelant, pas un manque de
capacité matérielle. Le refus était attendu. En revanche, le transport regroupait
les erreurs de validation, d'accès système et d'exécution sous un même message :
`Invalid input or unavailable local capacity`.

Le premier appel erroné n'était pas un test négatif préparé. Les vérifications
contrôlées menées ensuite ne changent pas ce constat.

## Correctif local

- `DocumentHashMismatch`, sous-classe de `ValueError`, distingue la validation
  d'empreinte sans changer le classement ni les entrées valides.
- Le handler de contexte convertit cette erreur en un code allowlisté.
- Le transport renvoie `document_hash_mismatch`, `invalid_arguments`,
  `local_resource_unavailable` ou `tool_execution_failed` selon le cas.
- Le texte contient un diagnostic fixe et une action ; les protocoles récents
  reçoivent également `parcimonia.mcp-tool-error/v1` dans `structuredContent`.
- Les messages d'exception, chemins et textes fournis ne sont pas réfléchis.
  Une sortie d'outil mal sérialisable est une erreur d'exécution, pas une faute
  des arguments. `retryable=false` et `auto_act_allowed=false` restent explicites.
- La copie vendored du sélecteur correspond exactement à sa source. Le runtime
  adapté conserve son empreinte amont et décrit la modification dans SOURCES.json.
  L'inventaire FILES.json est actualisé, sans changement d'installation.

Les erreurs d'arguments sont distinguées des erreurs d'accès `OSError`. Cette
classification ne constitue pas un diagnostic de quantité de RAM, de GPU ou
de capacité d'un modèle. Les propositions d'abstention restent des résultats
consultatifs ordinaires, pas des erreurs transformées en capacité indisponible.

## Vérifications

Preuves locales : `runs/mcp-error-diagnostics-20261102/`, ignoré par Git.

- `before.xml` : la régression sur le transport réel échoue avant le correctif,
  faute de code d'erreur structuré. Ce résultat attendu est conservé.
- `targeted-final-v2.xml` : **149 réussites**, dont 24 nouveaux cas ; sélection,
  cache, quotas, import MCP, diagnostics, confidentialité et provenance du plugin.
- `installed_stdio.jsonl`, `candidate_stdio.jsonl`, `comparison.json` : même
  mauvaise entrée sur les deux copies ; message ambigu dans la copie installée,
  `document_hash_mismatch` dans le candidat. La réponse sur l'entrée valide est
  exactement identique. Les fichiers de l'installation restent inchangés.
- Les causes simulées de défaut d'accès et d'erreur interne sont testées comme
  classification du transport ; elles ne prouvent pas une panne matérielle réelle.
- `full-suite.xml` : **4 286 réussites, 6 skips et 34 sous-tests réussis**, zéro
  échec ou erreur. Python 3.13.5, pytest 9.0.3, racine du dépôt ; Shotcut placé
  en tête du PATH du processus uniquement pour les tests médias natifs.
- Syntaxe analysée avec le profil Python 3.10, liens relatifs, archive candidate,
  inventaire et espaces finaux vérifiés. `git diff --check` passe. Cela ne vaut
  pas exécution de la suite sur Python 3.10 ni qualification native du candidat.

Mécanisme choisi : diagnostic et tests locaux déterministes. L'évaluation
consultative Botte Secrète s'est abstenue ; aucune route devinée n'a été exécutée.

## État de livraison

Un candidat local est conservé dans
`runs/mcp-error-diagnostics-20261102/parcimonia-local-diagnostics-candidate.zip`
(empreinte dans `comparison.json`). C'est un snapshot de sources non publié,
pas une nouvelle release ni une installation qualifiée dans Codex.

**Le plugin actuellement chargé conserve son ancien comportement.** Aucune
entrée du cache installé, configuration globale, session native ou service
partagé n'a été remplacé ou redémarré. Les appels stdio du candidat ne sont
pas une preuve de mise à jour de la surface native.

Avant application : qualifier le candidat, préparer une version de distribution
distincte et un rollback, obtenir l'accord pour remplacer l'installation active,
puis vérifier les nouveaux diagnostics dans une surface native fraîche.
Le corpus indépendant de fichiers utiles reste un chantier séparé.

Coordination de cette livraison : reçu `fb536dfd3237f42d231530cd5e79b4f5`,
propriétaire `01a19d17-641e-7492-b1ea-41322917cf26`. Vérifier sa libération
effective et acquérir un nouveau reçu à la reprise.
