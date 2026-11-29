# Pilote d'observation visuelle indépendante

`tiberium_ai.independent_visual_review.apply_observation` prend une résolution visuelle existante et une observation externe comportant ses propres notes et preuves. Les empreintes du contrat, de la capture et de la résolution doivent correspondre ; l'identifiant déclaré de l'observateur doit différer de celui de l'évaluateur source. Les inventaires doivent être complets et un élément `not_visible` ou `uncertain` ne peut recevoir une note. Les résultats restent soumis à revue et n'autorisent aucune action automatique.

Les empreintes et l'identifiant déclaré assurent un rattachement, pas l'authentification de l'observateur ni la preuve de son indépendance. L'hôte doit les établir. Une note évaluée par un observateur reste subjective et peut être erronée. Le rapport matérialisé porte l'identité de l'observateur ; la résolution source et ses réserves restent liées séparément. Ce pilote est local et non installé dans le plugin actif.

## Essai du 16 novembre 2026

Un premier agent a observé indépendamment quatre nouvelles captures du même projet, sans voir les sorties du modèle local, puis un second agent a revu en aveugle les sorties A/B. Le modèle local `qwen3.5-4b-3d-coder` s'est abstenu sur l'écran de chargement : seules trois captures sur quatre ont produit une comparaison exploitable. Les captures ne constituent ni une série avant/après ni un échantillon représentatif.

Sur 12 éléments des trois captures comparables, la revue finale relève pour la référence puis le candidat : éléments visibles sans note 1 puis 3 ; éléments non identifiables notés 2 puis 0 ; descriptions contenant une affirmation non étayée 10 puis 0. Les trois éléments visibles sans note du candidat sont des ciels que l'observateur initial a jugés incertains et que le relecteur final juge visibles. La divergence est conservée : l'indépendance n'assure pas la vérité visuelle.

Sur six résultats de critères, la référence les mettait tous en attente ; le candidat propose six notes accompagnées de preuves que la revue finale considère étayées. Les notes restent subjectives. Les trois décisions du candidat restent `review` ; la quatrième capture reste abstention. Les 11 appels du modèle local, y compris les deux appels de la capture échouée, ont rapporté 20 324 tokens (16 663 entrée, 3 661 sortie). Les tokens de l'observateur et du relecteur ne sont pas disponibles : ce n'est donc pas un coût complet. 58 tests ciblés passent.

Après la revue aveugle, un défaut de provenance a été corrigé : le rapport portait encore l'identité de l'évaluateur initial alors que les notes étaient celles de l'observateur. `provenance_replay.json` vérifie sur les mêmes données que seul l'identifiant/version change et que les décisions restent `review`. Le code gelé utilisé à l'essai est conservé séparément dans les preuves.

Preuves : `C:/Users/redga/.codex/visualizations/2026/11/14/01a1dad4-1281-7c52-9517-62c3ae10e838/independent_visual_20261116/`.
