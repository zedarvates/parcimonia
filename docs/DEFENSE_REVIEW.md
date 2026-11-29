# Revue défensive locale

Lancer la recette `defense-review` pour produire des questions, les preuves
attendues et les corrections à envisager. Le catalogue propose les domaines
`web`, `game`, `anticheat`, `client`, `transport` et `updates`.

```powershell
'{"domains":["game","transport","updates"],"changed_paths":["src/networking/openssl.zig","Core/Patcher.cs"]}' |
  parcimonia defense-review
'{"path":"C:/builds/client.zip"}' | parcimonia release-inventory
```

Sans filtre de domaine, le catalogue complet est émis. Les chemins peuvent
provenir d'un diff local. Les correspondances lexicales changent l'ordre des
cartes. La sortie contient l'empreinte du catalogue et le statut initial
`unverified` pour chaque contrôle. Un nom de fichier ne constitue pas une
preuve de comportement. Conserver avec la revue les reçus de test et leur
périmètre, selon le [workflow de preuves](EVIDENCE_WORKFLOW.md).

L'inventaire accepte un dossier ou une archive ZIP locale. Il signale des
noms associés aux secrets, aux symboles de debug et aux liens ou chemins
d'archive suspects. Il ne lit pas le contenu des fichiers et n'extrait aucun
fichier. Il borne l'inventaire à 20 000 entrées et affiche au plus 100 signaux.
Les ZIP multi-disques et ZIP64 ne font pas partie du format pris en charge.
Un inventaire sans signal couvre uniquement les règles de nommage.
