# Pilote de visibilité pour le scoring des captures

`tiberium_ai.visibility_scoring.gate_visibility` est un pilote local séparé, non branché au serveur MCP installé. Il reçoit un contrat de scoring, un rapport évalué et un inventaire complet de visibilité associé au même contrat et à la même empreinte d'image. Les états sont `visible`, `not_visible` (non identifié dans l'image) et `uncertain` ; ils constituent des observations fournies par l'appelant, pas une vérité vérifiée.

Pour `not_visible` et `uncertain`, le pilote remplace les notes par élément par `null`, conserve le rapport original dans les overrides et demande une revue. Une note zéro d'un élément considéré visible est conservée. Les empreintes du rapport source et de l'observation sont enregistrées ; aucun travail n'est exécuté automatiquement. Le scoring global peut toujours contenir des affirmations erronées : il n'est pas corrigé par ce filtre. Une mauvaise classification de visibilité peut masquer un élément réellement visible.

## Essai réservé du 16 novembre 2026

Trois captures distinctes du même projet ont été annotées avant l'inférence. Le même modèle vision local `qwen3.5-4b-3d-coder` a produit la référence (un appel de scoring par image) et le candidat (un appel visibilité puis un appel scoring et le filtre). Une revue indépendante a ensuite examiné les sorties A/B à l'aveugle. Les captures étant de scènes différentes, ce test ne mesure pas la progression entre itérations.

Sur 12 évaluations d'éléments par condition, la revue a relevé :

| Observation | Référence | Candidat |
| --- | ---: | ---: |
| Notes sur éléments non identifiables | 2 | 0 |
| Notes sur éléments de visibilité incertaine | 3 | 2 |
| Éléments visibles laissés sans note | 0 | 1 |
| Affirmations visuelles non étayées | 8 | 5 |
| Verdicts favorables / défavorables / incertains | 3 / 5 / 4 | 7 / 2 / 3 |

Ces catégories se chevauchent. Le candidat met à tort le ciel visible en inconnu sur la troisième capture ; les deux conditions produisent encore des affirmations globales incertaines. Les décisions sont `continue` pour les trois références et `review` pour les trois candidats ; cela reflète les overrides, pas une preuve que le travail est achevé.

Le serveur local rapporte 5 547 tokens (3 658 entrée, 1 889 sortie) pour la référence et 8 625 (6 679 entrée, 1 946 sortie) pour le candidat, soit **55,5 % de plus** en incluant tous les appels de visibilité. Il ne s'agit pas de tokens facturés ni d'une mesure de coût global. Cet essai ne démontre pas une économie de tokens ni une absence de perte de qualité. Trois captures apparentées et une revue indépendante ne permettent pas d'estimer une performance générale.

Preuves et protocole gelé : `C:/Users/redga/.codex/visualizations/2026/11/14/01a1dad4-1281-7c52-9517-62c3ae10e838/visibility_scoring_20261116/`. Les réponses natives, le rapport original, les overrides, les annotations initiales, le paquet anonyme, la revue et les mesures y sont conservés. Le script `analyze.py` contrôle les empreintes gelées et agrège les mesures de l'essai.
