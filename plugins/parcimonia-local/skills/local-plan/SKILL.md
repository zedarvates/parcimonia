---
name: local-plan
description: Comparer des routes de calcul sur ressources fraîches et mesures de qualité, avec abstention explicite.
---

Utiliser parcimonia_local_hardware pour observer l'hôte, puis parcimonia_local_plan avec request, snapshot et candidates.
Chaque mesure doit correspondre au workload_sha256 et au hardware_key de l'hôte, avoir au moins trois essais tous validés par un vérificateur nommé et dater de moins de 24 heures.
Les ressources doivent dater de moins de 60 secondes. Garder des réserves de 5 Gio de RAM, 6 Gio d'engagement, 15 Gio de disque.
Les latences incluent le démarrage à froid ou à chaud. Ne pas additionner la VRAM de plusieurs cartes. NPU non qualifié dans cette version.
Les rapports fournis restent non attestés. Ne jamais exécuter une route sur la seule proposition, ni inventer une mesure, un coût ou une qualité manquants.
Un verrou lourd inconnu bloque toute proposition lourde. Le plugin ne réserve pas Odin et n'autorise aucune commande externe.
Pour des documents déjà fournis, utiliser parcimonia_local_context : références, hashes et omissions, sans texte persisté. Les scores sont lexicaux.
Pour éviter de transmettre tout le corpus à l'agent, préférer botte_local_sources lorsque l'hôte a explicitement configuré son alias de projet.
Pour vérifier une action liée à une reconnexion, utiliser parcimonia_local_reconnect avec les pièces client et serveur du même essai. Conserver les résultats inconnus si le relevé ne couvre pas l'action.
Pour comparer des séquences déclarées vers le même objectif, utiliser parcimonia_local_sequential_plans. Préserver les limites dures, les axes de comparaison et les préférences du demandeur.
Pour choisir un test qui distingue des hypothèses déclarées, utiliser parcimonia_local_probe_plan. Pour une sonde binaire portant sur une seule exigence, utiliser parcimonia_local_probe_result avec le plan épinglé et l'observation liée. Garder les hypothèses si la preuve reste indéterminée.
Pour continuer une série de sondes binaires, appeler parcimonia_local_probe_continue avec la requête et le modèle d'origine, tous les reçus ordonnés et les plafonds initiaux. Utiliser next_plan comme proposition. Une hypothèse restante ne suffit pas à valider une exigence sans preuve.
Pour couvrir les exigences sur plusieurs étapes, appeler parcimonia_local_probe_continue avec objective verify_requirements et trials vide pour obtenir le premier plan. Garder cet objectif et les mêmes plafonds par sonde lors des rejeux.
Pour borner le coût ou le délai estimé de toute la chaîne, fixer max_total_estimated_cost ou max_total_estimated_latency_ms au premier appel et les conserver dans les appels suivants. Lire chain_budget pour connaître les estimations imputées aux reçus examinés et les limites restantes.
Si la boucle renvoie needs_preference, exposer les options de choice_plan ou de next_plan. Une fois la décision prise, transmettre preferred_probe_id pour établir le plan et recopier ce champ dans l'essai correspondant lors du rejeu.
Pour comparer une ou deux sondes avec des plafonds cumulés, utiliser parcimonia_local_probe_advise_two. Conserver les options à égalité jusqu'à un choix explicite. Utiliser parcimonia_local_probe_follow_two avec cette sélection et la liste des reçus. Repartir du next_plan proposé et conserver la sélection à chaque rejeu.
Si le but est de couvrir les preuves requises, demander l'objectif verify_requirements et conserver cet objectif dans selection. Un pass projeté reste une hypothèse tant que le reçu n'a pas été vérifié.
