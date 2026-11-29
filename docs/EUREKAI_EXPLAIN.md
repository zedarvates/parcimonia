# Explication consultative avec EurekAI

Le module `tiberium_ai.eurekai_explain` calcule une décision avec le conseiller local. Si la question cible un rejet, il peut l'expliquer avec `parcimonia-v3` sur `http://192.168.1.47:8001/v1`. C'est une commande explicite ; aucun modèle n'est appelé par le conseiller seul.

L'entrée JSON contient `request`, `snapshot`, `candidates`, `question` et éventuellement `focus`, l'identifiant de la route rejetée à expliquer. Les mesures et les ressources doivent être actuelles au moment de produire la décision. À partir d'un dépôt installé, ou avec `src` dans `PYTHONPATH` :

```powershell
python -m tiberium_ai.eurekai_explain .\entree-parcimonia.json
```

Sans `focus`, une proposition qualifiée renvoie directement le motif `mesure_qualifiee` (`explanation_source=deterministic`, sans modèle ni appel réseau). Pour expliquer une abstention, fournir l'identifiant de la route rejetée dans `focus`.

Pour l'axe `lot`, `motif_lot` peut valoir `mauvais_fichier` ou `echec_qualite`. Le code correspondant doit être présent dans les motifs de la route ciblée ; sinon le résultat est `no_axis_evidence` sans appel au modèle. Sans ce champ, le comportement précédent reste disponible.

Avec `focus`, on peut ajouter `"axe": "relevé"` (fraîcheur du relevé de ressources), `"axe": "lot"` (charge couverte, date, présence ou qualité des essais) ou `"axe": "machine"` (identité de la machine mesurée). Par exemple : `"focus": "cpu-distant", "axe": "lot"`. Le connecteur ne propose au modèle que les motifs de cet axe pour la route visée et refuse toute réponse hors axe. Si aucun motif ne correspond, le résultat est `no_axis_evidence`, sans explication ni appel au modèle. Le rapport, sa proposition ou son abstention restent intacts. Sans axe, le comportement des appels existants est conservé.

Pour un rejet ciblé, le module transmet une version compacte du rapport et la question. Il vérifie le nom du modèle, le JSON, l'état, l'identifiant de la route, l'appartenance du motif à la route ciblée et `auto_act_allowed=false`. Une réponse acceptée indique `explanation_source=model`. Si l'inférence échoue ou que la réponse est rejetée, le rapport déterministe est conservé et l'explication reste vide. Une explication valide reste soumise à l'appréciation du lecteur : un motif existant peut ne pas répondre à la question.

Le résultat indique `execution=not_run` et `requires_agent_review=true`. La commande n'appelle aucun exécuteur, même en cas de proposition valide.

Sur Odin, un modèle LM Studio chargé sous le nom `parcimonia-v3-odin` peut aussi expliquer le rapport. Lancer le serveur LM Studio sur la boucle locale, puis utiliser `--backend lmstudio` (port 1234, modifiable avec `--lmstudio-port`). Cette variante appelle `/api/v1/chat` avec la réflexion désactivée, sans intégration d'outils et sans enregistrer de chat via l'API. Il n'y a pas de bascule automatique entre les deux fournisseurs.

La voie vision est séparée : sélectionner `lfm3-vl-2b-base` sur EurekAI ou le modèle de base avec son projecteur dans LM Studio. Le module d'explication ne soumet aucune image.
*** Add File: D:/finetuner/parcimonia-eurekai-odin-20261108/preuves/mcp-plan-reel.json
{
  "schema": "parcimonia.local-compute/v1",
  "status": "proposed",
  "selected": "odin-cpu-json",
  "qualified": [
    {
      "id": "odin-cpu-json",
      "device": "cpu",
      "estimated_completion_p95_ms": 0.0625,
      "reported_cloud_cost_usd": 0
    }
  ],
  "rejected": [
    {
      "id": "gpu-json-non-mesure",
      "reasons": [
        "availability_unknown",
        "measurement_missing"
      ]
    }
  ],
  "objective": "latency",
  "auto_act_allowed": false,
  "evidence_trust": "host_reported_not_independently_attested",
  "electricity_cost": null,
  "end_to_end_speedup": null
}
