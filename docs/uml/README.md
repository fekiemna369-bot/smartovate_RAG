# Modélisation UML

Application des 7 diagrammes UML essentiels (support SMT-UML-2026-07) au système RAG.
Les sources sont au format PlantUML.

| # | Diagramme | Fichier | Question à laquelle il répond |
| --- | --- | --- | --- |
| 1 | Cas d'utilisation | [01-cas-utilisation.puml](01-cas-utilisation.puml) | À quoi sert le système ? Acteurs : consultant, ingénieur cloud, Bedrock, OpenSearch |
| 2 | Classes | [02-classes.puml](02-classes.puml) | Comment le code est-il structuré ? Domaine, ingestion, moteur RAG, API |
| 3 | Objets | [03-objets.puml](03-objets.puml) | Instantané du système pendant la question « Que faire en cas d'incident P1 ? » |
| 4 | Séquence | [04-sequence.puml](04-sequence.puml) | Ordre des échanges pour répondre à une question (Streamlit → API → Bedrock / OpenSearch) |
| 5 | Collaboration | [05-collaboration.puml](05-collaboration.puml) | Même scénario vu sous l'angle des liens entre objets (messages numérotés) |
| 6 | États-transitions | [06-etats-transitions.puml](06-etats-transitions.puml) | Cycle de vie d'un document : déposé → extrait → découpé → vectorisé → indexé / en échec |
| 7 | Activités | [07-activites.puml](07-activites.puml) | Pipeline d'ingestion avec couloirs (ingénieur, script, Bedrock, OpenSearch) |

Démarche suivie : cas d'utilisation (QUOI) → classes (structure) → séquence et collaboration
(dynamique d'une question) → états et activités (cycle de vie et processus d'ingestion).

## Générer les images

- **Docker** : `./scripts/render_uml.sh` (image `plantuml/plantuml`), produit un PNG et un SVG par
  diagramme dans ce dossier.
- **VS Code** : extension *PlantUML* (jebbs.plantuml), `Alt+D` pour prévisualiser, puis
  *Export Current Diagram*.
