# Importer un catalogue MCP hors réseau

`tiberium_ai.mcp_catalog.import_mcp_tools` transforme des captures de résultats
`tools/list` en un `ExecutionCatalog` existant et un rapport de provenance.
Il ne se connecte à aucun serveur et n'appelle aucun outil.

## Contrat borné

L'entrée historique est une liste ordonnée de 1 à 16 objets **résultat**, encodés
en octets UTF-8. `import_mcp_tool_responses` accepte aussi des réponses JSON-RPC
complètes et les identifiants de requête attendus, fournis séparément par l'hôte.
Budget cumulé : 2 Mio et 512 outils. Chaque page a au plus 100 000 valeurs JSON
et 64 niveaux. Clés et noms dupliqués, nombres non finis et Unicode invalide
sont rejetés. Les noms suivent le sous-ensemble sensible à la casse
`A-Z a-z 0-9 _ - .` sur 1 à 128 caractères.

Les pages intermédiaires doivent avoir un curseur non vide et distinct ; la
dernière ne doit pas en avoir. Une capture visiblement incomplète est refusée.
L'ordre et l'exhaustivité ne sont pas authentifiés : le rapport indique
`page_order=caller_supplied`, `listing_completeness=server_declared` et
`pagination_chain_unverified`. Aucune requête de page supplémentaire n'est faite.

La structure de base des descripteurs et les quatre annotations booléennes
connues sont contrôlées. Les extensions sont conservées et incluses dans les
empreintes. `inputSchema` et `outputSchema` doivent être des objets, mais leurs
règles JSON Schema ne sont pas évaluées. Aucun `$ref`, icône, chemin ou URL
incorporé n'est résolu.

La [spécification MCP des outils](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
définit la découverte paginée et les annotations non fiables par défaut.
Cet importeur est un profil borné de capture, pas un client complet du protocole.

## Identité et confiance

- `source_pages[].sha256` lie les octets exacts des captures fournies.
- `content_sha256` lie `canonical_json(descriptor).encode("utf-8")`, les octets
  du descripteur canonisé. Ce n'est ni une tranche brute du fichier de capture,
  ni une empreinte de l'implémentation du serveur.
- L'identifiant est `mcp:<server_id>:<name>`. L'espace de noms, `revision` et
  `observed_at` viennent de l'hôte ; ils n'authentifient pas le serveur.
- `catalog_sha256` suit le contrat existant d'`ExecutionCatalog`. Les outils
  sont triés ; un changement de descripteur change son empreinte.

Toutes les facettes restent `unknown`, avec `tags=null`, y compris les effets,
le réseau et la disponibilité. Une annotation favorable ou une extension
`verified=true` ne change pas ce statut. Une présence dans une liste ne prouve
pas la disponibilité actuelle ou l'absence de modification du code serveur.

Les descripteurs sont conservés sous `untrusted_descriptor` pour examen. Même
des instructions contenues dans leur texte restent des données. Le rapport
peut contenir des métadonnées privées ; il ne faut pas le publier automatiquement.
Les curseurs ne sont pas recopiés dans le rapport.

Un filtre exigeant des effets ou une disponibilité connus refuse ces profils,
même non strict. Une politique vide peut seulement les rendre candidats ;
`auto_act_allowed=False` reste inchangé. La qualification ultérieure exige des
preuves d'implémentation, dépendances et attestations séparées selon
[le contrat des profils](EXECUTION_PROFILES.md). L'import ne les fournit pas.

## Utilisation

Depuis la racine, avec le paquet installé ou `PYTHONPATH=src` :

```powershell
python examples/import_mcp_catalog.py examples/fixtures/mcp_tools_list.json --server-id fixture --revision fixture/1 --observed-at 2026-11-02T12:00:00+01:00 --output runs/mcp-catalog-20261102/import.json
```

Le répertoire de sortie doit exister et le fichier doit être nouveau. Plusieurs
chemins peuvent être fournis dans l'ordre des pages. L'entrée est entièrement
validée avant création de la sortie. Une panne d'écriture peut laisser une
sortie partielle : ne pas la prendre pour preuve d'un import réussi. La fixture
est synthétique et ne correspond à aucun serveur connecté.

Pour des réponses JSON-RPC complètes, fournir une liste JSON d'identifiants
attendus, dans l'ordre des fichiers :

```powershell
python examples/import_mcp_catalog.py capture-response.json --response-ids '[2]' --server-id notes --revision capture/1 --observed-at 2026-11-02T12:00:00+01:00 --output runs/import-response.json
```

Cette variante refuse les réponses d'erreur, les enveloppes ambiguës et les
identifiants ne correspondant pas exactement. L'entier `1`, la chaîne `"1"`,
le booléen `true` et le flottant `1.0` ne sont pas interchangeables. Les identifiants
attendus sont des entiers ou chaînes non vides, au plus 256 octets UTF-8, distincts
dans une capture. Une concordance ne prouve ni l'envoi de la requête ni l'identité
du répondant : `request_response_binding=caller_supplied_expected_ids`.

`response_envelopes` conserve le hash et la taille des octets bruts de chaque
réponse, avec l'identifiant attendu. `source_pages` désigne alors les octets
canoniques des résultats extraits, signalés par
`source_page_encoding=canonical_result_utf8`. Ne pas les présenter comme une
tranche d'octets brute de l'enveloppe. Les budgets de capture et toutes les gardes
de l'importeur historique restent appliqués. Aucun transport n'est ajouté.

```python
from pathlib import Path
from tiberium_ai.mcp_catalog import import_mcp_tools
from tiberium_ai.execution_profiles import ExecutionCatalog

report = import_mcp_tools(
    [Path("capture-result.json").read_bytes()],
    server_id="notes", revision="capture/1",
    observed_at="2026-11-02T12:00:00+01:00",
)
record = report["catalog"]
catalog = ExecutionCatalog(record["catalog_version"], record["profiles"])
```

## Décision d'architecture — 2 novembre 2026

**Statut :** implémenté localement ; une capture du plugin installé a été
importée et un appel natif distinct vérifié. Voir
[la qualification réelle](../wiki/journals/REPRISE_MCP_REEL_2026-11-02.md).
Une capture et un appel réussis ne fournissent aucune attestation générale d'effets.

**Contexte :** les profils et attestations existaient, sans pont de découverte
MCP vers leur catalogue. Un SDK réseau ajouterait des dépendances sans établir
la confiance dans les déclarations.

**Décision :** importer explicitement les captures, réutiliser `ExecutionCatalog`,
séparer provenance des descripteurs et qualification des effets.

| Option | Effort | Conséquence |
| --- | --- | --- |
| Import hors réseau retenu | Petit module sans dépendance ajoutée | Capture fournie par l'hôte, rejouable |
| Découverte réseau intégrée | Transport, authentification, SDK, délais | À examiner après qualification du besoin |
| Déduire les effets des annotations | Peu de code | Écarté : déclaration insuffisante pour établir les propriétés |

**Suites :** corpus indépendant de fichiers utiles et mesure des omissions,
puis qualification supplémentaire des effets et de l'identité du runtime avant
toute éventuelle attestation séparée. Aucun profil importé n'est promu ici.
