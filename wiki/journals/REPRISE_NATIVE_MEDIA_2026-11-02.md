# Reprise Parcimonia — qualification native média — 2 novembre 2026

**Suite effectuée :** [capture du catalogue MCP réel](REPRISE_MCP_REEL_2026-11-02.md),
import de réponses RPC et revue d'un outil, sans attestation automatique.

## Résultat vérifié

L'anomalie de [la reprise MCP](REPRISE_MCP_CATALOG_2026-11-02.md) était liée au
choix d'exécutable : ffprobe de 2013 prioritaire dans le PATH, et distribution
9.0.2 statique dépassant le budget existant de 64 Mio. Aucune limite de la sonde
n'a été relevée et aucun binaire n'a été remplacé.

Une recherche locale a identifié des distributions partagées déjà installées.
La chaîne **Shotcut** a été exercée sur les trois fixtures. Krita fournit aussi
un ffprobe 7.1.1 de petite taille ; sa chaîne n'a pas été qualifiée dans ces essais.

| Outil qualifié | Taille de l'exécutable | Version observée |
| --- | --- | --- |
| `C:\Program Files\Shotcut\ffprobe.exe` | 225 336 octets | `n8.0-16-gd8605a6b55` |
| `C:\Program Files\Shotcut\ffmpeg.exe` | 467 000 octets | `n8.0-16-gd8605a6b55` |

Le hash du fichier exécutable est observé avant/après ; cela n'authentifie pas
la distribution ni les DLL chargées. Les essais portent sur le chemin des
métadonnées de fixtures, pas sur la reconnaissance sémantique ou un décodage complet.

## Modifications

- `examples/native_media_demo.py` accepte `--ffprobe` et `--ffmpeg`, ainsi que
  les paramètres nommés d'API correspondants. Sans choix explicite, la découverte
  historique par PATH est conservée. Aucun fallback après un choix explicite
  invalide ; les arguments sont validés avant la génération.
- `tests/test_native_media_demo.py` ajoute 20 cas indépendants des installations :
  absence de découverte implicite, propagation des choix, absence de sonde après
  échec de génération, validation anticipée et codes CLI.
- [Documentation de reproduction](../docs/ASSET_NATIVE_MEDIA.md) mise à jour.
- Les modules de production de sonde et d'empreinte restent inchangés, ainsi que
  les autres travaux préexistants. Aucun commit, push ou téléchargement.

## Contrôles réellement effectués

Python 3.13.5, pytest 9.0.3, racine `C:\TiberiumAI`.
Preuves locales : `runs/native-media-20261102/` (ignoré par Git).

- `protocol.xml` : **91 réussites**, dont les 20 nouveaux cas.
- `native-qualified.xml` : **20 réussites**, aucun skip natif.
- `qualification.json` et `explicit-{wav,audio-mp4,video-mp4}.json` : les trois
  vraies commandes CLI passent en désignant les exécutables explicitement,
  sans toucher au PATH de leur environnement. Recherche de tags : un résultat
  attendu par fixture. Hashes des deux exécutables identiques avant/après.
- `full-suite.xml` : **4 216 réussites, 6 skips, 34 sous-tests réussis**, zéro
  échec ou erreur. PATH du processus de test préfixé par le dossier Shotcut.
- Syntaxe du fichier d'exemple analysée avec le profil Python 3.10, sans prétendre
  à une exécution des tests sur cet interpréteur. `git diff --check` passe.

Le PATH global reste inchangé. Un appel par défaut dans un autre environnement
peut donc encore trouver l'ancien ffprobe. La réussite n'est pas une qualification
de tous les outils présents sur la machine ni des autres versions de Python.

## Reproduire

```powershell
$env:PYTHONPATH = 'C:\TiberiumAI;C:\TiberiumAI\src'
python examples/native_media_demo.py --kind wav --ffprobe 'C:\Program Files\Shotcut\ffprobe.exe'
python examples/native_media_demo.py --kind audio-mp4 --ffprobe 'C:\Program Files\Shotcut\ffprobe.exe' --ffmpeg 'C:\Program Files\Shotcut\ffmpeg.exe'
python examples/native_media_demo.py --kind video-mp4 --ffprobe 'C:\Program Files\Shotcut\ffprobe.exe' --ffmpeg 'C:\Program Files\Shotcut\ffmpeg.exe'
```

Pour les tests historiques utilisant PATH, depuis la racine :

```powershell
$savedNativeTestPath = $env:PATH
try {
    $env:PATH = 'C:\Program Files\Shotcut;' + $savedNativeTestPath
    python -m pytest -q
} finally {
    $env:PATH = $savedNativeTestPath
}
```

Adapter les chemins à la machine ; ne pas installer ou lancer Shotcut lui-même.

## Prochaine action

Reprendre le deuxième point du cycle MCP : capture autorisée d'un vrai catalogue,
puis examen séparé des effets et de la fraîcheur d'un outil. Une capture seule
ne crée pas d'attestation ni d'autorisation d'appel. Le corpus indépendant de
fichiers utiles reste ensuite à préparer avant toute modification du sélecteur.

Coordination : reçu `cd13b570487564f52d323a33d0ec935c`, propriétaire
`01a19d17-641e-7492-b1ea-41322917cf26`. Consulter sa libération effective dans
le registre et acquérir un nouveau reçu à la prochaine reprise.
