# Parcimonia : axes de développement et connexions possibles

Étude du 2 novembre 2026 sur le checkout local `79ff14c`, avec travaux
préexistants préservés. Les liens externes ont été consultés à cette date.
Ces priorités n'activent aucune route et ne promettent pas d'économie.

## Backlog proposé

| Priorité | Axe et connexion | Existant à réutiliser | Livraison et critère de sortie |
| --- | --- | --- | --- |
| P0 | Catalogue MCP → profils d'exécution | `execution_profiles.py`, attestations, filtres | [Importeur livré](MCP_CATALOG.md), puis [trois outils réels importés et un outil relu](../wiki/journals/REPRISE_MCP_REEL_2026-11-02.md). Les attestations générales restent séparées |
| P0 | Observabilité → comparaison jusqu'au résultat vérifié | `measurement.py`, `observations.py`, vérificateurs | Tâche indépendante préenregistrée, baseline et candidat sur la même entrée ; mesurer préparation, démarrage, exécution, vérification et échecs. Les absences de métriques restent nulles |
| P1 | Graphe de preuves → contexte utile et complémentaire | `task_followup.py`, `re_investigation.py`, relations d'assets | Adaptateur explicite source/test/preuve/complément. Sur une tâche tenue à part, retrouver les fichiers utiles omis et signaler les preuves périmées |
| P1 | Runtime local → identité, file et résidence des modèles | Clients locaux, profils et budgets | Un fournisseur versionné, avec attente, chargement, destination et indisponibilité observés. Une destination inconnue interdit une qualification locale |
| P1 | Contraintes temporelles et ressources → faisabilité de plans | Diagnostic booléen et réduction 2-SAT | Petit contrat RAM/fenêtres temporelles ; témoin contrôlable ou abstention en cas de contention, sans conclure à une impossibilité générale |
| P2 | Extraction multimodale → corrections mesurées | OCR/PDF, inspection média, catalogue, revue | Fichiers avec corrections indépendantes ; précision, omissions et taux de revue avant index sémantique. Aucun modèle ne valide ses propres propositions |

Le graphe proposé n'est pas déjà implémenté. Relations d'assets et traces
d'investigation sont des contrats différents à rapprocher avec des révisions
explicites. Les contraintes dépassant 2-SAT restent hors du solveur actuel.

## Liens examinés et application possible

**MCP.** La [spécification des outils](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
sert de référence au premier incrément : découverte, qualification et permission
d'appel restent séparées. Le pont peut servir à Botte Secrète et à d'autres
fournisseurs sans coder leurs noms dans le moteur. Import local implémenté ;
aucun nouveau serveur connecté.

**OpenTelemetry.** Les [conventions sémantiques officielles](https://opentelemetry.io/docs/specs/semconv/)
offrent un vocabulaire pour relier les observations à une chaîne de télémétrie.
Proposition : export local optionnel sans contenu de prompts, mapping versionné,
valeurs manquantes explicites. Un export ne transforme pas une déclaration de
coût en facture ni une latence interne en durée de tâche. Aucun exporteur ajouté.

**Ollama.** La [compatibilité documentée](https://docs.ollama.com/api/openai-compatibility)
est partielle et les usages présentés comprennent local et cloud. Un adaptateur
doit contrôler les opérations prises en charge et la destination effective du
modèle. Une adresse loopback seule ne suffit pas à qualifier toute l'inférence
de locale. Proposition de contrat fournisseur ; aucun basculement du client.

**Botte Secrète / ShardJEPA.** Les connexions sont déjà décrites dans
[INTEGRATIONS.md](INTEGRATIONS.md). Les rendre mesurables par un manifeste MCP
pour le premier et une prédiction spécialisée avec vérificateur pour le second.
Leur présence dans un catalogue ne démontre ni qualité ni gain. Pas d'entraînement.

## Séquence de reprise

1. Qualifier l'import MCP et conserver tests et artefacts.
2. Préparer un corpus indépendant de tâches/fichiers attendus avant de modifier
   le sélecteur ; tracer les ratés et le coût total plutôt que le seul classement.
3. Comparer une baseline déterministe et un seul candidat sur ce corpus.
4. Choisir entre graphe de contexte et télémétrie selon les erreurs et métriques
   manquantes. Entraîner seulement si les erreurs résiduelles le justifient.

Les anciennes mesures restent historiques. Cette recherche ne réévalue ni la
qualité des modèles, ni les économies en production, ni un serveur tiers réel.

## Anomalie constatée pendant cette livraison

**Suivi :** le point ci-dessous est résolu dans un environnement local qualifié,
sans modification des gardes. Les exécutables déjà installés avec Shotcut passent
les 20 tests natifs ; la suite complète atteint 4 216 réussites, 6 skips et
34 sous-tests réussis. Les démonstrations proposent désormais un choix explicite
des deux outils. [Preuves et reproduction](../wiki/journals/REPRISE_NATIVE_MEDIA_2026-11-02.md).
Les résultats suivants restent ceux de la première campagne.

Le groupe ciblé de 92 tests passe. La suite complète depuis la racine termine
avec 4 179 réussites, 6 skips, 5 échecs et 12 erreurs, tous ces échecs/erreurs dans
`test_asset_native_media_integration.py`. Deux exécutables installés ont été
diagnostiqués sur la même fixture WAV : le `ffprobe` de 2013 donne
`backend_version_unusable` ; le 9.0.2 de 227 621 376 octets donne
`executable_identity_unavailable`, car le contrôle actuel borne l'exécutable à
64 Mio. La suite globale n'est donc pas validée sur cet environnement.

**P0 de qualification :** choisir explicitement un binaire compatible avec les
versions et le budget actuels, ou concevoir une évolution revue du contrat
d'identité borné. Ne pas supprimer la vérification ni transformer ces échecs
en skips. Les exécutables et le PATH global n'ont pas été remplacés.
Preuves : `runs/mcp-catalog-20261102/native-environment.json` et les JUnit du
même dossier. Ce constat apporte un cas réel à l'axe de qualification des runtimes.
