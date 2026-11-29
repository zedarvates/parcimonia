# Pilote de résolution visuelle provisoire

`tiberium_ai.visual_resolution.resolve_visual` présente les notes des éléments dont la visibilité est contestée comme des hypothèses explicites, non utilisables pour la décision. La note effective reste inconnue et la décision reste `review`. Les deux sens de désaccord sont pris en compte ; les éléments bruts et les réserves sont préservés dans la source gardée. Une hypothèse n'établit pas qu'un élément est visible.

En l'absence d'une validation indépendante, toutes les notes et affirmations des résultats de critères sont mises en attente avec un texte neutre et leurs sources conservées. C'est une abstention sur les critères, pas une reconstruction de conclusions exactes. Les descriptions par élément peuvent encore contenir des affirmations non étayées ; la correction ne les vérifie pas. Aucun travail n'est exécuté automatiquement. Ce module expérimental n'est pas intégré au plugin installé.

## Essai du 16 novembre 2026

Quatre nouvelles captures, toutes du même projet et non une séquence avant/après, ont reçu une annotation indépendante avant l'inférence puis une revue A/B aveugle. Les variantes partagent les trois appels par image du modèle vision local `qwen3.5-4b-3d-coder` ; les variantes déterministes n'ajoutent aucun appel.

Sur 16 éléments par variante, la revue trouve dans chaque variante zéro élément clairement visible sans note effective, quatre éléments non identifiables notés, trois éléments incertains notés et sept descriptions non étayées. La nouvelle présentation expose deux hypothèses, contre une pour la précédente. Les deux nouvelles hypothèses concernent des éléments jugés non identifiables : le test réservé ne démontre pas une récupération d'élément visible.

Sur huit résultats de critères, la précédente présente huit notes et trois affirmations non étayées selon la revue ; la nouvelle n'expose plus de note ni d'affirmation factuelle, mais met les huit résultats en attente. Elle réduit donc totalement la couverture des critères. Les quatre décisions sont `review`.

Les 12 appels partagés ont coûté 21 503 tokens locaux rapportés (17 685 entrée, 3 818 sortie). Le coût de la revue indépendante n'est pas mesuré. Le rejeu distinct des trois conflits injectés historiques expose les trois notes comme hypothèses ; ce rejeu n'est pas une nouvelle validation réservée. 52 tests ciblés passent.

Preuves : `C:/Users/redga/.codex/visualizations/2026/11/14/01a1dad4-1281-7c52-9517-62c3ae10e838/visual_resolution_20261116/`.
