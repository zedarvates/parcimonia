---
title: "Décider si un SFT local apporte un gain à Parcimonia"
category: Architecture
status: "Cadrage terminé ; expérimentation à réaliser"
priority: High
timebox: "Premier incrément : protocole ; expérimentation bornée à 300 épisodes synthétiques"
created: 2026-10-20
updated: 2026-10-20
owner: "Projet Parcimonia"
tags: [technical-spike, decision-model, sft]
---

# Question et décision

Un petit modèle spécialisé peut-il améliorer une décision récurrente de
Parcimonia, à qualité finale comparable et coût total inférieur aux mécanismes
existants ? La recommandation est de construire d'abord un banc local vérifiable.
Le SFT reste un bras expérimental ultérieur, conditionné par les résultats des
baselines. Le présent incrément livre le protocole, pas un modèle entraîné.

## Sources et portée

- [Vidéo Discover AI](https://www.youtube.com/watch?v=yfepTKKhgKg), transcription
  et description consultées le 19 octobre ; pas d'inspection image par image.
- [JevAgentHarness, version 1 du papier](https://arxiv.org/html/2610.21412v1),
  consulté les 19 et 20 octobre : sections 2–5 et annexes sur l'entraînement
  constituent les références pour l'expérience à reproduire.
- [Dépôt des auteurs](https://github.com/JevAgentHarness/JevAgentHarness).

Le principe transférable est d'évaluer les décisions dans une trajectoire,
d'inclure les états après erreur et de calibrer la délégation. Les économies et
scores publiés appartiennent aux expériences des auteurs. Ils ne sont pas des
objectifs ni des mesures de Parcimonia. Les réponses du professeur restent des
annotations auxiliaires : une confiance élevée ne remplace pas un résultat
vérifié. La vidéo ne suffit pas à conclure que le GRPO est inutile en général.

## Base locale relue

| Élément | Réutilisation | Limite |
| --- | --- | --- |
| `decision_json.py`, `reflex.py` | État structuré canonique et questions typées | Le schéma seul ne prouve pas la pertinence |
| `task_context.py` | Disponibilité et validité du contexte déclaré | Ne retrouve pas les informations absentes |
| `signature_cascade.py` | Budgets, repli et raisons explicites | Le prédicteur de signature reçoit encore le prompt historique |
| `reflex_calibrate.py` | Calibration liée à question, schéma et backend | Les fixtures ne constituent pas une calibration réelle admissible |
| `jeff_backend.py`, `laya_backend.py` | Adaptateurs existants et identité versionnée | Aucun chargement ni nouvelle mesure dans cet incrément |

Voir [contrats](../DECISION_CONTRACTS.md),
[cascade](../CONTEXT_SIGNATURE_CASCADE.md) et
[pilote local](../archive/LOCAL_DECISION_PILOT.md). Les résultats de six cas du pilote
sont des observations historiques limitées. Les demandes privées non annotées
ne doivent pas être transformées en vérité terrain par leurs prédictions.

## Décision ciblée

Le premier banc porte sur le choix d'un mécanisme pour une extraction ou un
calcul simple dans un document structuré fourni par l'hôte. Les choix sont
`deterministic`, `retrieval`, `local_model`, `escalate`, avec possibilité
d'abstention. Ce choix est une proposition de route, sans autorité d'exécution.

Les contrôles de contexte manquant, périmé ou invalide restent déterministes et
précèdent le modèle. Apprendre à recopier `collect_context` ou `repair_context`
ne justifierait pas un SFT. Un modèle n'est intéressant que pour une difficulté
résiduelle mesurée, par exemple reconnaître une reformulation non couverte.

L'entrée versionnée devra contenir : objectif, état observé, options éligibles,
identité et capacités des mécanismes, contexte effectivement disponible avec
provenance, budget restant, étape précédente et erreur éventuelle. Les données
externes sont distinctes des règles de l'hôte. Un adaptateur v2 explicite sera
nécessaire ; ne pas modifier silencieusement le protocole historique.

## Vérité terrain et trajectoires

Le générateur produit des petits tableaux, requêtes et résultats calculables.
Un vérificateur indépendant contrôle la valeur finale et les contraintes.
Il peut exister plusieurs routes correctes : conserver l'ensemble des routes
admissibles et leurs coûts mesurés, plutôt qu'inventer une unique étiquette.
Une route non exécutée a un résultat et un coût inconnus, pas un échec supposé.

Inclure des épisodes de reprise : donnée remplacée, résultat mal formé,
référence périmée, outil indisponible et budget épuisé. Une correction demandée
doit modifier l'état observé avant la décision suivante. L'oracle du simulateur
est valide seulement pour ses règles ; il ne prouve pas la vérité d'un cas réel.

Pour chaque exemple futur : `episode_id`, `group_id`, `split`, `state_version`,
hash de l'état, options et versions, réponse de chaque bras, distribution du
professeur si disponible, ensemble admissible vérifié, identité du vérificateur,
preuve du résultat, coûts connus/inconnus et état suivant. Les labels et preuves
restent hors de l'entrée du modèle. Un désaccord non résolu exclut l'exemple du
SFT ; il reste compté dans le rapport d'exclusion.

## Plan borné

1. Construire et tester un générateur/rejeu hors réseau de 300 épisodes au plus.
   Séparer par familles de documents et reformulations avant toute sélection :
   150 entraînement, 75 développement/calibration, 75 test gelé. Toutes les
   étapes, variantes et reprises d'un épisode restent dans le même groupe.
2. Comparer règles seules, règles + récupération et cascade existante. Les
   backends non exécutés sont explicitement `not_run`. Un faux backend teste le
   protocole et ne compte jamais comme inférence ou économie de modèle.
3. Ajouter les bras Jev existant et petit modèle non adapté sur les mêmes états,
   puis seulement un bras SFT si une erreur résiduelle justifie son coût.
   Figer checkpoint, runtime, matériel, entrée et budget avant comparaison.
4. Choisir les seuils sur développement, puis évaluer une fois sur test.
   Ajouter un lot distinct de changements de vocabulaire, schéma et outils.
5. Avant toute conclusion d'usage réel, évaluer des épisodes indépendamment
   annotés et autorisés, séparés par conversation/provenance et paraphrases.

Le nombre de 300 borne le premier banc technique ; il ne constitue pas un calcul
de puissance statistique ni une taille suffisante démontrée pour entraîner.
Si les règles résolvent tout le banc, conclure que le SFT n'y est pas justifié.

## Mesures et critères de sortie

- Réussite de l'épisode entier, erreurs acceptées, couverture, abstentions,
  escalades et récupération après erreur, avec effectifs et incertitude.
- Latence p50/p95, appels, tokens, RAM/VRAM et coût complet : préparation,
  récupération, inférence, vérification, échecs et secours. Chargement à froid
  séparé du régime chaud ; énergie et monnaie inconnues restent inconnues.
- Coût d'annotation et d'entraînement séparé, avec nombre d'utilisations requis
  pour amortissement lorsque les mesures permettent de le calculer.

La première sortie attendue est un rapport reproductible de baselines et de
qualité du corpus. La promotion éventuelle exige ensuite une marge de
non-infériorité fixée avant le test selon le risque, une incertitude compatible
avec cette marge et un gain de ressources mesuré. Un test trop petit donne
`inconclusive`, même si aucune erreur n'y est observée.

## Résultat du présent incrément et suite

Cadrage documentaire uniquement ; aucun entraînement, téléchargement, appel
payant ou routage activé. Les modifications locales préexistantes sont conservées.
Pas de résultat expérimental nouveau ni de décision de promotion.

Prochaine action : implémenter le générateur et le rejeu déterministes dans de
nouveaux fichiers, avec tests de séparation des groupes, vérité terrain,
transitions après erreur et comptabilité des coûts inconnus. Le rapport doit
distinguer explicitement fixtures, inférence réelle et validation en usage réel.
