# Pilote d'arbitrage de visibilité et de preuves

`tiberium_ai.visibility_scoring_v2.adjudicate` ajoute au filtre de visibilité une seconde observation et un audit des assertions de chaque critère. Les observations sont liées par empreintes au contrat, à l'image et au rapport source. Le premier filtre et le rapport brut sont conservés.

Une seconde observation `visible` permet de retrouver une note d'abord masquée ; tout désaccord reste une réserve demandant une revue. Une seconde observation `uncertain` ou `not_visible` face à une première observation `visible` masque la note et préserve l'original. Les notes et arguments des critères dont l'audit juge les assertions `unsupported` ou `uncertain` sont mis en attente et conservés dans les réserves. L'audit ne démontre pas que les assertions qu'il accepte sont vraies, et les scores rétablis restent provisoires. Aucun travail n'est exécuté automatiquement.

Ce module est expérimental et non connecté au plugin installé. Les tests unitaires ne suffisent pas à établir la justesse visuelle : le protocole d'essai réservé et ses preuves se trouvent sous `C:/Users/redga/.codex/visualizations/2026/11/14/01a1dad4-1281-7c52-9517-62c3ae10e838/visibility_v2_20261116/`.

La décision doit passer par `tiberium_ai.visibility_decision_v2.decide_adjudicated` : un appel direct à `decide` sur le seul rapport ne voit pas les réserves externes. Ce défaut a été observé pendant l'essai ; la couche de décision a été ajoutée ensuite et les décisions ont été recalculées sur les réponses conservées, sans nouvelle inférence. Elle maintient `review` dès qu'une réserve ou un masquage antérieur existe.

## Résultat de l'essai réservé

Sur trois captures distinctes du même projet et 12 éléments par condition, une revue indépendante en aveugle a trouvé 0 élément visible à tort sans note dans les deux versions, mais la version avec arbitrage a rétabli une note pour un élément non identifiable (0 dans la version précédente). Les notes attribuées à des éléments incertains sont passées de 1 à 2. Les affirmations non étayées restent à 8 sur 12 éléments. Le défaut de ciel masqué n'a donc pas été reproduit sur cet échantillon et son amélioration n'est pas établie.

Sur six résultats de critères par condition, la revue a trouvé six résultats contenant des affirmations non étayées dans la version précédente, et quatre dans la nouvelle ; les deux autres ont été mis en attente. Des faits certains peuvent néanmoins être perdus dans cette mise en attente. Les deux observations et l'audit sont produits par le même modèle local : ils ne sont pas indépendants. Seule la revue finale A/B est indépendante.

Le serveur local rapporte 11 302 tokens pour les deux appels de l'ancienne version et 17 061 avec l'audit ajouté (+51,0 %). Les appels initiaux sont les mêmes dans les deux conditions. Trois images liées et une revue ne suffisent pas pour une conclusion générale ni une économie de tokens.

Après cette revue, `visibility_conservative.hold_disputed_restorations` garde les rétablissements contestés comme alternatives provisoires, en maintenant la note inconnue et la décision en revue. Un rejeu postérieur remet en attente les notes d'eau et de végétation de la troisième image. Cette modification a été faite après avoir vu les résultats : **elle n'a pas encore reçu une nouvelle validation aveugle** et peut maintenir à tort une note inconnue sur un élément réellement visible.
