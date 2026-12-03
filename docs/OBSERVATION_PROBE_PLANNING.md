# Choisir le prochain test selon ses résultats attendus

Ce prolongement de TASK-113 compare les sondes déjà déclarées à partir d'un
petit modèle d'hypothèses fourni par l'appelant. Il réutilise
`review_observations` et ne remplace ni le registre, ni l'admission de l'hôte,
ni l'investigation existante. La bibliothèque ne lance aucun test.

Le premier contrôleur classe les sondes par couverture des preuves manquantes,
puis latence. Couvrir beaucoup d'exigences ne dit pas si les résultats possibles
permettraient de distinguer les causes envisagées. Le nouveau comparateur ajoute
ce calcul limité, sans probabilité inventée.

## Entrée et liaison à la tâche

```python
from tiberium_ai.probe_planning import plan_observation_probes

report = plan_observation_probes(
    observation_request, planning_model,
    max_estimated_latency_ms=50, max_estimated_cost=0,
    now=1000,
)
```

La requête originale garde exactement le contrat des
[observations vérifiées](VERIFIED_OBSERVATIONS.md). L'adaptateur recalcule les
identités, les dates et les états ; un rapport entrant déclaré « prêt » ne les
remplace pas. Les sondes et leur latence viennent de cette requête.

Le modèle fermé `parcimonia.probe-planning-model/v1` contient :

| Champ | Signification |
| --- | --- |
| `task_id`, `task_revision` | Identité exacte de la tâche |
| `revision` | Révision déclarée du modèle |
| `observation_request_sha256` | Empreinte canonique de la requête originale |
| `cost_unit` | Une unité commune explicite pour tous les coûts et leur plafond |
| `hypothesis_ids` | De 2 à 64 scénarios déclarés distincts |
| `probes` | Au plus 32 modèles de sondes, par identifiant existant |

Chaque modèle de sonde possède `id`, `estimated_cost`,
`unmodelled_outcome_possible` et `outcomes`. Chaque résultat possède `id` et
`hypothesis_ids`. Les groupes doivent être non vides, disjoints et couvrir toutes
les hypothèses. Une sonde sans modèle reste signalée, sans score inventé.
Les identifiants sont uniques dans leur portée et les références inconnues sont
refusées. Les entrées sont bornées à 1 Mio et les nombres à `[0, 10**18]`, sans
booléens ni nombres non finis. Un budget de 65 536 visites, incluant les clés et
les occurrences partagées, borne aussi le parcours avant sérialisation.
Les empreintes contrôlent la cohérence des données,
pas leur authenticité.

## Comparer sans fabriquer de probabilités

Pour `N` hypothèses et des groupes de résultats de tailles `n₁ … nₖ`, le calcul
conserve le plus grand groupe et compte `N − max(n₁ … nₖ)` hypothèses éliminables
au minimum **parmi les résultats du modèle déclaré**. Aucune distribution uniforme
n'est supposée. Il ne s'agit ni d'une entropie mesurée, ni d'une probabilité de
réussite, ni d'un gain réel garanti.

Exemple avec quatre hypothèses :

| Test déclaré | Tailles des groupes | Élimination minimale dans ce modèle |
| --- | --- | ---: |
| Résumé identique dans tous les cas | 4 | 0 |
| Contrôle déséquilibré | 1 + 3 | 1 |
| Contrôle équilibré | 2 + 2 | 2 |
| Diagnostic qui distingue chaque cas | 1 + 1 + 1 + 1 | 3 |

Un test sans pouvoir discriminant reste exclu du choix. Si une issue
non modélisée est explicitement possible, les métriques restent inconnues et
aucune recommandation n'est tirée de cette partition. Déclarer le contraire
constitue une hypothèse de l'appelant, pas une preuve d'exhaustivité des causes.
Un timeout, une erreur ou un résultat inattendu réel demande de revoir le modèle.

## Budgets et compromis explicites

Les plafonds portent sur une seule prochaine sonde. `None` signifie sans plafond ;
le nombre `0` est une vraie contrainte. Sous un plafond actif, une estimation
inconnue ne permet pas d'admettre le test. Les comparaisons de bornes restent
exactes, y compris avec de grands entiers et flottants.

Les candidats admissibles forment un front de compromis : moins d'hypothèses
restantes dans le pire cas déclaré, moins de latence et moins de coût estimés.
Un candidat n'en domine un autre que si toutes les latences et tous les coûts
des deux sont connus, sans dégradation d'une dimension et avec une amélioration
d'au moins une. Des coûts inconnus rendent les options incomparables. Aucun
poids implicite ne transforme une inconnue en zéro.

| Résultat | Sens |
| --- | --- |
| `proposed` | Un seul candidat subsiste sur le front ; proposition consultative |
| `needs_preference` | Plusieurs compromis subsistent ; aucune sonde choisie |
| `abstained` | Aucun candidat utile ne satisfait les conditions déclarées |
| `blocked` | Un échec actuel des observations reste présent |
| `ready` | Les observations actuelles disent toutes « pass » ; aucun nouveau test proposé |

Le rapport conserve le contrôle d'observations, les motifs d'exclusion, le front
et les empreintes de la requête, du modèle et du rapport. Un échec courant
empêche toute proposition. Une seule hypothèse supposée restante ne constitue
pas une observation « pass » et n'entre pas dans ce contrat de comparaison.

## Démonstrateur et limites

### Utiliser la CLI dans une tâche Codex

`parcimonia probe-plan --input plan-input.json` prend
`observation_request`, `planning_model` et, si nécessaire, `now`,
`max_estimated_latency_ms` ou `max_estimated_cost`.
Après la sonde, `parcimonia probe-result --input result-input.json` prend les
mêmes champs, plus `receipt`, `expected_plan_sha256` et `planned_at`.
`planned_at` reprend `result.reviewed_at` du plan et `now` désigne la date
de relecture du reçu. Conserver les plafonds du premier appel.

Les deux commandes acceptent aussi un objet JSON sur stdin. Un rapport
consultatif valide sort avec le code 0 et `calls: 0`, y compris quand il
indique un blocage ou une preuve indéterminée. Le code 2 signale une entrée
invalide. Lire `result.status` pour décider de la suite.

Le candidat Parcimonia Local expose aussi
`parcimonia_local_probe_plan` et `parcimonia_local_probe_result` via MCP.
Les objets d'entrée reprennent ceux de la CLI. Le plugin utilise l'horloge
de l'hôte pour la relecture. Fournir `planned_at` depuis le plan épinglé
et laisser le plugin établir `reviewed_at`.

### Réexaminer les hypothèses après une sonde binaire

`review_binary_probe_result` relit un résultat de sonde. Cette première
version accepte une proposition unique portant sur une seule exigence, dont
les branches prédéclarées portent les identifiants `pass` et `fail`.
L'appelant conserve l'empreinte `report_sha256`, la date et les plafonds du
plan. La fonction recalcule ce plan à partir de la requête et du modèle
originaux.

Le reçu `parcimonia.binary-probe-receipt/v1` contient exactement `schema`,
`plan_sha256`, `probe_id` et `observation`. Cette observation suit le format
existant et doit être postérieure au plan. La branche est déduite du résultat
validé par `review_observations`. Une preuve incompatible, périmée, future ou
inconnue conserve toutes les hypothèses. Un `fail` peut écarter des hypothèses
tout en maintenant la mission à `blocked`.

Les hypothèses exclues le sont à l'intérieur du modèle déclaré. Une
hypothèse restante n'atteste pas sa cause et le rapport reste consultatif.

### Continuer une série de sondes binaires

```sh
parcimonia probe-continue --input chain.json
```

Le fichier conserve l'`observation_request` et le `planning_model` d'origine.
`trials` contient de 1 à 32 essais dans l'ordre, avec `receipt`,
`expected_plan_sha256` et `planned_at` pour chacun. Les champs facultatifs
`max_estimated_latency_ms` et `max_estimated_cost` fixent les plafonds de
chaque sonde et doivent rester identiques au fil du rejeu. Le champ `now`
fixe l'heure commune à laquelle apprécier la fraîcheur des preuves.

Avec `objective: "verify_requirements"`, la même commande accepte
`trials: []` pour produire le premier plan. Renvoyer ensuite la requête,
le modèle et l'objectif d'origine avec les reçus ordonnés. Le planificateur
propose les confirmations encore nécessaires même après avoir isolé
une seule hypothèse. Si une confirmation valide contredit le modèle,
la tâche reste bloquée et toutes les hypothèses initiales sont rouvertes.
`max_estimated_cost` et `max_estimated_latency_ms` s'appliquent à chaque
sonde. En complément, `max_total_estimated_cost` et
`max_total_estimated_latency_ms` bornent toute la chaîne. En présence
d'un plafond cumulé, démarrer avec `trials: []` et conserver les plafonds
d'origine lors de chaque rejeu. Ils font partie de l'empreinte du plan.

`chain_budget` présente la somme des estimations des reçus réexaminés
et le solde de chaque plafond fixé. Une sonde dont l'estimation manque
sur un axe plafonné est exclue. Après un reçu périmé, le compteur inclut
la sonde de ce reçu si son plan a été vérifié, puis le rejeu s'arrête.
`all_submitted_receipts_reviewed` indique si d'autres reçus ont été
ignorés. Ces sommes décrivent les estimations déclarées. Pour comparer à
l'avance plusieurs parcours à deux sondes, utiliser `probe-advise-two`.

Après avoir réexaminé des reçus, il est possible de relever un plafond
cumulé sans réémettre les plans précédents. Garder les plafonds d'origine
au niveau principal. Ajouter une `budget_revision` contenant
`expected_reviewed_receipts_sha256` (repris de `chain_budget`) et le nouveau
plafond de coût, de délai ou les deux. Seuls les plafonds déjà fixés
peuvent être relevés. Le plan suivant engage la révision et les
estimations déjà imputées restent déduites. Recopier la révision dans
l'entrée `trials` du plan correspondant lors des rejeux suivants. Si une
preuve antérieure expire, la révision située après cette preuve ne
s'applique pas.

Si la boucle s'abstient uniquement à cause du plafond cumulé pour une
sonde donnée, `chain_budget.revision_options` peut proposer le plus petit
relèvement utilisable pour cette sonde. L'option fournit une
`budget_revision` liée aux reçus déjà réexaminés. Les estimations inconnues
et les plafonds requis hors des bornes du format restent sans proposition.
Les plafonds par sonde et les exigences de preuve continuent à s'appliquer.

Si la boucle renvoie `needs_preference`, les sondes à départager figurent
dans `choice_plan.frontier_probe_ids` en mode couverture et dans
`next_plan.frontier_probe_ids` en mode diagnostic. Renvoyer le même
historique avec `preferred_probe_id` pour établir le plan du choix retenu.
Seules les sondes admissibles sur le front courant et compatibles avec un
reçu binaire peuvent être choisies. Dans `trials`, recopier ce champ
dans l'essai de la sonde choisie pour que le rejeu reconstitue son empreinte.

La commande reconstitue chaque plan et vérifie son empreinte avant de
réexaminer la preuve. Si une preuve expire, les hypothèses que cet essai
avait écartées redeviennent possibles et les essais suivants ne sont pas
appliqués. `submitted_trials`, `reviewed_trials` et `applied_trials` indiquent
jusqu'où le rejeu a pu aller.

Une retransmission canonique du même essai garde sa première position
et compte une seule fois dans le calcul des preuves et du budget.
`duplicate_trials` compte ces retransmissions et `submitted_trials`
inclut toutes les entrées reçues. Modifier le reçu, le plan ou une
option de rejeu donne un essai distinct, soumis à la vérification normale.
La limite de 32 éléments inclut les retransmissions. Le suivi d'une
sélection à deux sondes accepte au plus deux essais distincts.

`next_plan` contient la proposition suivante quand le rejeu permet d'avancer.
Après une exclusion, le calcul repart des hypothèses restantes et se limite
aux sondes binaires portant sur une seule exigence. Avec une seule hypothèse
restante, les exigences encore sans preuve restent visibles dans
`observation_review`. La commande s'exécute hors ligne et ne lance aucune
sonde.

Dans Codex, `parcimonia_local_probe_continue` accepte les mêmes entrées sans
le champ `now`. L'horloge de l'hôte fixe la date de réexamen.

### Démonstrateur

```sh
python examples/observation_probe_planning.py
```

Le démonstrateur construit un cas de reconnexion : sous un budget de 50 ms et
de zéro unité de coût, le contrôle de session est proposé ; sans plafond,
le diagnostic plus discriminant et plus coûteux reste un compromis à choisir.
L'heuristique existante privilégie toujours le résumé couvrant trois exigences,
alors que son résultat déclaré ne distingue aucun scénario. Ce contraste est
une comparaison de règles sur des données construites, pas une mesure terrain.
Il conserve aussi l'abstention pour une issue non modélisée et le blocage après
un échec. Le résultat binaire de fixture écarte deux hypothèses et maintient
la collecte de preuves pour les autres exigences. Aucun client, serveur,
modèle, sonde ou poste réel n'est contacté.

`auto_act_allowed`, `reservation_performed` et `execution_performed` restent faux.
Les latences et coûts sont des estimations fournies par l'appelant. Le résultat
ne prouve ni qualité du test, ni vérité des hypothèses, ni disponibilité des
outils, ni économie. L'hôte doit vérifier ces éléments et ses autorisations avant
un éventuel appel. Après un vrai résultat, reconstruire le modèle et sa liaison
à la requête actualisée avant un nouveau conseil.

Le contrôle d'observations et sa copie vendue restent identiques. Cette extension
est une API de bibliothèque ; les outils MCP et les plugins installés gardent
leur surface existante. Voir aussi [investigation](RE_INVESTIGATION.md),
[mesures](MEASUREMENT.md) et [backlog](../kanban.md).

La revue indépendante a comparé 300 cas générés de partitions, coûts et plafonds
à un oracle séparé. Elle a aussi fait corriger l'amplification du parcours par
des objets Python partagés ; une régression en sous-processus avec délai maximal
conserve ce cas. Les tailles maximales valides ont été contrôlées séparément.
Le démonstrateur passe en Python normal et optimisé (`-O`). Ces vérifications
portent sur le contrat et son calcul, sans mesure de qualité terrain.

### Évaluation du choix sur plusieurs sondes

```sh
python examples/observation_probe_scoring_audit.py
```

Le script compare le choix immédiat de Parcimonia au nombre minimal de sondes
nécessaires dans le pire cas pour isoler une hypothèse. Il explore les arbres
de diagnostic possibles à partir des partitions déclarées. Les sondes
simulées ont le même coût et le même délai déclarés.

Sur 1 000 cas générés avec une graine fixe, 169 comportent des hypothèses
impossibles à départager. Parmi les 831 autres, les 128 choix uniques
atteignent le minimum, et 703 cas requièrent une préférence. Dans 8 de ces
703 cas, les sondes à égalité au premier tour n'ont pas la même profondeur
dans le pire cas.

Un contre-exemple conservé à part montre la limite du score. La sonde
choisie sépare neuf hypothèses en groupes de quatre et cinq. Même avec
des choix optimaux ensuite, elle demande jusqu'à cinq sondes au total.
Commencer avec une séparation moins équilibrée permet d'isoler chaque
hypothèse en quatre sondes au maximum.

Ce calcul isole la qualité du choix de sonde. Il suppose des résultats
connus et toutes les sondes disponibles à chaque étape, y compris après un
`fail` simulé. La boucle de vérification garde son arrêt après un échec
bloquant. Le script ne mesure ni les délais réels ni les économies de jetons.

### Évaluation avec arrêt après un échec

```sh
python examples/operational_probe_scoring_audit.py
```

Cette seconde simulation autorise une deuxième sonde uniquement après un
`pass` de la première. Elle compare toutes les premières sondes admissibles
au front de Pareto du score immédiat. Les deux méthodes choisissent leur
meilleure suite sous les mêmes plafonds cumulés. Elles minimisent dans l'ordre
le nombre maximal d'hypothèses restantes, le coût estimé et le délai estimé.
Les hypothèses encore possibles lors d'un arrêt sur `fail` comptent dans ce
maximum. Chaque sonde porte sur une exigence distincte.

Sur 1 000 cas simulés, le choix sur deux sondes réduit ce maximum dans 437 cas,
dont 40 sans hausse du coût ni du délai estimés.
Dans 146 des 437 cas, le score immédiat proposait un choix unique. Les deux
méthodes obtiennent le même score dans 528 cas. Dans les 35 autres, le maximum
d'hypothèses est identique et le choix sur deux sondes améliore le coût ou, à
coût égal, le délai. Les traces du rapport montrent où la boucle s'arrête
et quelles hypothèses restent possibles dans chaque branche.

### Conseil consultatif sur deux sondes

```sh
parcimonia probe-advise-two --input advice.json
```

Le fichier reçoit `observation_request`, `planning_model`,
`max_total_estimated_cost` et `max_total_estimated_latency_ms`. Le champ
`now` est facultatif. Les deux plafonds cumulés sont obligatoires. La
commande applique le classement de la simulation aux sondes binaires
mono-exigence qui ont un coût et un délai connus. Une deuxième sonde porte
sur une autre exigence et reste conditionnée au `pass` de la première.

Le rapport lie son conseil aux empreintes de la requête, du modèle et du
plan immédiat recalculé. `best_from_immediate_frontier` montre le meilleur
score à deux sondes accessible depuis le front du plan immédiat, quand ce
front contient une sonde admissible. `first_probe_options` conserve les
premiers choix à égalité. Dans les options de suite, `null` signifie que
l'arrêt après une sonde obtient le même score.

Le champ facultatif `objective` vaut `diagnose` par défaut. Avec
`verify_requirements`, le premier critère devient le nombre d'exigences
qui resteraient sans preuve si toutes les sondes prévues réussissaient.
Les critères de diagnostic, de coût et de délai départagent ensuite
les options. Le résultat projette cette couverture dans
`remaining_requirements_after_pass`. Les plafonds cumulés et l'arrêt
après un échec s'appliquent aux deux objectifs. Pour couvrir une exigence
restante, `verify_requirements` peut aussi proposer une sonde dont le
modèle prévoit seulement `pass`, même avec une seule hypothèse restante.
Ce plan porte `verification_only: true`. Une preuve valide de `fail` dans
ce cas bloque la tâche, rouvre l'ensemble des hypothèses initiales et
signale `model_conflict: true`. Une preuve incompatible ou périmée reste
indéterminée.

Ce rapport est consultatif. Il ne lance aucune sonde et son empreinte ne
sert pas de reçu à `probe-result` ou `probe-continue`. Ces commandes
continuent à vérifier l'empreinte d'un plan de sonde.

### Épingler un choix et rejouer ses reçus

```sh
parcimonia probe-follow-two --input follow.json
```

Le fichier conserve l'`observation_request` et le `planning_model` d'origine.
`selection` contient `expected_advice_sha256`, `advised_at` (le `reviewed_at`
du conseil), `first_probe_id`, `after_pass_probe_id` et les deux plafonds
cumulés d'origine. Mettre `null` pour `after_pass_probe_id` si le conseil
propose de s'arrêter après une sonde.
Recopier aussi `objective: "verify_requirements"` s'il a été demandé.

Commencer avec `trials: []`. Le `next_plan` résultant fournit son empreinte et
son `reviewed_at`. Renvoyer ces valeurs dans `expected_plan_sha256` et
`planned_at` avec le `receipt`, au même format que pour `probe-continue`.
Conserver exactement la même sélection lors des rejeux. Même si deux choix
partagent la première sonde, modifier la suite change l'empreinte de son plan.

La suite est proposée après un `pass` valide et seulement si la première
preuve reste utilisable. Un `fail` arrête la boucle. Si la première preuve
expire, le rejeu la réexamine et écarte le reçu qui en dépend. Comme pour les
autres commandes, le champ facultatif `now` permet un rejeu hors ligne à une
date donnée. Les rapports restent consultatifs.

Dans Codex, les mêmes parcours sont accessibles via
`parcimonia_local_probe_advise_two` et `parcimonia_local_probe_follow_two`.
Le plugin utilise l'horloge de l'hôte. Le champ `now` est réservé à la CLI.

Les deux commandes et outils de rejeu acceptent `report_detail: "compact"`.
Cette projection garde le verdict, les états des exigences, les motifs de
refus, le budget et les empreintes des plans. Le champ
`full_report_sha256` désigne le rapport complet calculé avec la même date
de réexamen. Pour établir un reçu, utiliser toujours
`next_plan.report_sha256` et `next_plan.reviewed_at`. En cas de compromis,
les candidats du front restent visibles. Le rapport complet reste le
format par défaut.

`probe-plan` et `probe-advise-two` acceptent aussi ce champ. Le
`report_sha256` du format compact reste celui du rapport de planification
complet. Utiliser cette empreinte comme `expected_plan_sha256` pour la
sonde ou `expected_advice_sha256` pour épingler une sélection à deux sondes.
Les options admissibles et le score retenu restent visibles.

`probe-result` accepte aussi le format compact. Le rapport conserve
l'issue, les empreintes du plan et du reçu, les hypothèses retenues
et écartées ainsi que les motifs de refus. `full_report_sha256` désigne
la relecture complète effectuée à la même date.

Depuis Parcimonia Local 0.4.20, les cinq outils acceptent aussi
`report_detail: "next_step"`. Ce format conserve les verdicts, la
revue des observations, les choix, les budgets et les champs
nécessaires pour soumettre le reçu suivant. La sonde déjà choisie
expose son ID, ses exigences et ses estimations. Les détails de
calcul et certaines empreintes intermédiaires sont dans le rapport
complet. Si le meilleur score et le meilleur score issu du front
immédiat sont égaux, seul `best_score` apparaît. Si le front du
plan ne contient que la sonde choisie, son ID apparaît dans
`next_probe`.

Pour retrouver le rapport complet d'une exécution passée, conserver
les arguments d'origine et repasser par la CLI avec `now` égal à
`reviewed_at` et `report_detail: "full"`. Passer l'empreinte reçue
à `--expect-report-sha256`, en prenant `report_sha256` pour les
plans et conseils et `full_report_sha256` pour les rapports de
relecture. Si le rapport complet recalculé porte une autre empreinte,
la CLI renvoie `report_sha256_mismatch` (code 2).
