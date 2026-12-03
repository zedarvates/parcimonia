# Parcimonia Local 0.4.20 — candidat

Proposer des routes de calcul et des fichiers utiles à partir de mesures et de sources vérifiées par empreinte.

Python 3.10+ doit être installé et accessible avec la commande `python`.
Le paquet utilise seulement la bibliothèque standard. Aucun téléchargement,
modèle, installation globale ou service réseau au démarrage.

Pour vérifier le transport sans modifier Codex : lancer `python -I -B server.py`
dans le dossier extrait, puis envoyer initialize, notifications/initialized,
tools/list et tools/call en JSON-RPC, un objet par ligne.

Pour tester dans Codex, ajouter le dossier à un marketplace local puis installer
le plugin et ouvrir une nouvelle session qui le charge. La découverte des outils
et un appel réel dans cette session sont nécessaires pour qualifier cette surface.
Les outils se nomment `parcimonia_local_plan`, `parcimonia_local_hardware`,
`parcimonia_local_context`, `parcimonia_local_observations`,
`parcimonia_local_reconnect`, `parcimonia_local_sequential_plans`,
`parcimonia_local_screenshot_progress`, `parcimonia_local_probe_plan`,
`parcimonia_local_probe_result`, `parcimonia_local_probe_continue`,
`parcimonia_local_probe_advise_two` et `parcimonia_local_probe_follow_two`.

Les outils de sonde classent des vérifications déclarées, puis réexaminent les
hypothèses à partir d'une preuve binaire liée au plan. Utiliser l'empreinte
`report_sha256` et la date `reviewed_at` du plan pour relire son résultat.
L'horloge du plugin évalue la fraîcheur des observations.

`parcimonia_local_probe_continue` reçoit la requête et le modèle d'origine
ainsi que la liste ordonnée des essais. Chaque essai contient son reçu,
l'empreinte attendue du plan et la date du plan. Si une preuve expire, le
rejeu s'arrête à cet essai. Les hypothèses écartées par cet essai et par les
suivants redeviennent possibles. Une éventuelle sonde suivante figure dans
`next_plan`.
Un essai retransmis à l'identique figure dans `duplicate_trials`.
Il compte une seule fois pour les preuves et les estimations de coût.
Avec `objective: "verify_requirements"`, commencer avec `trials: []`. Ce
mode poursuit les preuves manquantes après avoir isolé une seule hypothèse.
Conserver cet objectif et les mêmes plafonds par sonde à chaque rejeu.
Les champs `max_total_estimated_cost` et `max_total_estimated_latency_ms`
ajoutent des plafonds pour l'ensemble du rejeu. Avec ces plafonds, partir
d'une liste vide et conserver le budget d'origine à chaque appel.
Pour relever un plafond après des reçus déjà réexaminés, fournir une
`budget_revision` liée à `chain_budget.reviewed_receipts_sha256`.
Recopier ensuite la révision dans l'essai qu'elle a permis de planifier.
`chain_budget.revision_options` fournit les relèvements minimaux calculables
quand le budget cumulé est le seul obstacle. Ces options demandent un choix
explicite.
Si plusieurs sondes restent à départager, `choice_plan` décrit le front.
Indiquer le choix par `preferred_probe_id`, puis conserver ce champ avec
le reçu de la sonde choisie lors des rejeux.

`parcimonia_local_probe_advise_two` compare une ou deux sondes sous plafonds
cumulés de coût et de délai. Une fois le choix explicite, appeler
`parcimonia_local_probe_follow_two` avec la requête et le modèle d'origine,
la même sélection et les reçus ordonnés. Commencer avec `trials: []` pour
obtenir le premier plan. Les deux outils utilisent l'horloge de l'hôte.
Les champs sont décrits dans `docs/OBSERVATION_PROBE_PLANNING.md`.
Les cinq outils de planification et de relecture acceptent `report_detail: "compact"`.
Cette projection garde notamment l'empreinte du conseil ou du plan, les options
en cas d'égalité, les refus et le budget. Le format complet reste
disponible avec `report_detail: "full"`.
Utiliser `report_detail: "next_step"` pour les boucles qui enchaînent
les appels. Ce format conserve le verdict, les choix et refus, les
empreintes de continuation ainsi que la date et l'empreinte du
rapport complet. Garder les arguments d'origine pour la relecture.

Utiliser `objective: "verify_requirements"` pour privilégier la couverture
des exigences si les sondes réussissent. Garder ce champ dans `selection`
pour rejouer les reçus de ce choix.
Ce mode peut demander une confirmation même si une seule hypothèse reste
possible. Si un résultat valide contredit la seule issue prévue par le
modèle, le rapport signale `model_conflict` et rouvre les hypothèses.

`parcimonia_local_sequential_plans` contrôle les étapes, les dépendances et les
budgets d'alternatives poursuivant le même objectif. Le résultat conserve
les états inconnus et le front de Pareto sur les axes demandés. L'objet
`request` suit `docs/FEASIBILITY_DIAGNOSTICS.md` dans le dépôt.

`parcimonia_local_reconnect` compare les pièces client et serveur de la même
action. Un reçu retransmis garde son identifiant. Une action compte comme
observée une seule fois lorsque l'effet client et le relevé serveur complet
concordent. Le candidat distingue les actions après retour et les actions
antérieures réconciliées. Le format `request` est décrit dans
`docs/INCEPTION.md` dans le dépôt.

Les requêtes et réponses JSON-RPC sont bornées à 1 Mio chacune. Les identifiants
texte de requête ont une limite de 256 octets UTF-8. En cas de résultat trop
volumineux, l'outil renvoie `output_budget_exceeded` sans contenu partiel.
Le conseiller accepte aussi la tâche log_compact avec les mêmes gates de preuve.

La sélection de contexte prend des documents fournis ; elle ne lit aucun chemin.

## Diagnostics des appels

Un refus conserve `isError=true` et fournit un code stable dans le texte. Les
protocoles 2025-06-18 et 2025-11-25 reçoivent aussi un objet
`parcimonia.mcp-tool-error/v1` dans `structuredContent`.

| Code | Statut | Action proposée |
| --- | --- | --- |
| `document_hash_mismatch` | `invalid_input` | Relire le document et recalculer le SHA-256 des octets réellement fournis |
| `invalid_arguments` | `invalid_input` | Vérifier le schéma et les contraintes des arguments |
| `local_resource_unavailable` | `unavailable` | Vérifier l'accès et la disponibilité de la ressource locale |
| `tool_execution_failed` | `failed` | Examiner l'implémentation de l'outil |

Les erreurs d'accès système ne sont pas assimilées à un manque de RAM ou de GPU.
Les messages sont fixes et ne renvoient aucun texte de document, chemin privé,
contenu d'exception ou stack trace. `retryable=false` évite une relance aveugle ;
une correction des entrées peut précéder un nouvel appel explicite.
Le refus d'une empreinte incorrecte demeure obligatoire, même après un cache hit.

Le transport vendored comporte une adaptation locale de ces diagnostics.
`SOURCES.json` conserve l'empreinte du snapshot amont dans `upstream_sha256`,
décrit `local_modifications` et donne le hash adapté dans `sha256` ; `FILES.json`
inventorie les octets actuels. Cela ne prouve pas l'installation de ce candidat.

Les observations de capacité concernent uniquement l'hôte du processus et le
volume du plugin. GPU NVIDIA optionnel via nvidia-smi en lecture seule ; son
absence laisse la capacité GPU inconnue. L'absence de mesure ne vaut pas zéro.
La capacité d'un modèle ou d'un accélérateur ne se déduit jamais de son nom.

Les recommandations sont des propositions ; rapports hôte non attestés, aucune exécution ni réservation de ressources. Le coût d'électricité reste inconnu.

Voir PRIVACY.md, PUBLICATION.md, SOURCES.json et FILES.json.

Le candidat 0.4.3 ajoute `parcimonia_local_observations` avec un argument
`request`. Il compare les rapports fournis aux exigences datées de la tâche
exacte, conserve les rejets et propose une seule observation suivante.
`ready` signifie que les rapports actuels compatibles disent tous `pass` ;
ce résultat ne certifie ni leur vérité ni une autorisation. L’horloge utilisée
est celle de l’hôte du plugin. Aucune preuve n’est collectée ou enregistrée.
Le guide de développement est `docs/VERIFIED_OBSERVATIONS.md` dans le dépôt.
La version 0.4.2 reste le candidat de qualification distinct de la PR #39 ;
ce changement de source ne modifie aucun plugin installé.

### Reprise locale d’une boucle de sondes

L’hôte peut ajouter `--probe-journal /chemin/prive/probes.sqlite` aux arguments
de `server.py`. Utiliser un fichier distinct par profil, dans un répertoire
privé existant hors du paquet. Le catalogue par défaut ne change pas.

L’outil `parcimonia_local_probe_journal` accepte un `session_id` UUID choisi
par le client et un objet `scope` avec la requête et le modèle d’origine,
l’objectif et les plafonds. Garder la `reference_sha256` renvoyée avec chaque
rapport `next_step`. Pour avancer, envoyer le même UUID, cette référence et
`append_trial`. Pour voir la suite ou choisir une option, envoyer la référence
seule ou avec `budget_revision` et/ou `preferred_probe_id`. Reporter l’option
choisie dans le reçu suivant selon les règles de `probe-continue`. Seuls les
essais appliqués sont ajoutés au journal.

Si la réponse à un ajout est perdue, rejouer la même requête sur le même
journal, avec sa référence d’origine. Un ajout déjà accepté reste unique
même si d’autres reçus sont arrivés entre-temps. La réponse donne la référence
courante et le verdict recalculé avec l’heure de reprise. Garder une copie du
transcript pour le rejeu standard `probe-continue`, notamment si le journal
est absent ou incompatible après une mise à jour. Pour retirer une
boucle du journal, envoyer son UUID, sa référence courante et `close: true`.
Une réouverture obtient une nouvelle référence, même avec le même UUID.

Dans un nouveau journal, la requête d’ouverture peut contenir `scope` et
`trials` au même niveau, avec le transcript des reçus. Parcimonia l’enregistre
uniquement si le rejeu courant applique tous les reçus, chacun une fois. Les
preuves expirées, les entrées en double et les plans incompatibles sont
refusés. Conserver la nouvelle référence pour continuer la boucle. Les
anciennes requêtes d’ajout restent liées à leur journal d’origine.
Le journal accepte jusqu’à 16 boucles, avec 512 Kio sérialisés par boucle.

Les erreurs du journal indiquent une action dans `structuredContent.action`.
Une référence obsolète demande de reprendre la référence courante. Une
session absente ou un journal incompatible demandent de restaurer le
transcript. Si un reçu ou le transcript ne s’applique plus, vérifier les
observations avant de renouveler la tentative. L’erreur ne change pas les
reçus déjà enregistrés.

Une consultation ouvre le journal en lecture seule et ne crée pas de fichier
si le journal manque. Elle lit le dernier point de reprise validé. Les
opérations d’écriture gardent leur transaction SQLite exclusive entre
écrivains.

Pour sauvegarder la boucle, envoyer son UUID, sa référence courante et
`export: true`. La réponse contient `transcript` et son empreinte
`transcript_sha256`. Dans un nouveau journal, envoyer les champs `scope` et
`trials` du transcript avec l’UUID choisi. L’export reflète l’historique
accepté, même si les preuves ont expiré depuis. La restauration les revérifie.
Pour restaurer le contenu exact d’un export, transmettre son empreinte dans
`expected_transcript_sha256` avec `scope` et `trials`. Toute différence est
refusée avant le rejeu.
