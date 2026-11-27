# Documentation technique d'architecture

## 1. Vue d'ensemble

Le système se compose de deux flux indépendants qui partagent la même base vectorielle :

1. **Ingestion** (hors ligne, à la demande) : S3 → extraction → nettoyage → découpage →
   embeddings Titan → index k-NN OpenSearch Serverless.
2. **Question / réponse** (en ligne) : question → embedding Titan → recherche k-NN Top-K →
   prompt contextualisé → Claude 3 → réponse citant ses sources.

```mermaid
flowchart TB
    subgraph Ingestion
        S3[(S3 documents)] --> EX[Extraction<br/>pdfplumber / python-docx]
        EX --> CL[Nettoyage]
        CL --> CH[Découpage<br/>~800 tokens, overlap 10 %]
        CH --> EM1[Titan Embeddings V2]
        EM1 --> BULK[Bulk insert]
    end
    BULK --> IDX[(Index k-NN<br/>OpenSearch Serverless)]
    subgraph Requête
        Q[Question] --> EM2[Titan Embeddings V2]
        EM2 --> KNN[Recherche k-NN Top-5]
        KNN --> P[Prompt : contexte numéroté + question]
        P --> LLM[Claude 3 Haiku<br/>température 0]
        LLM --> R[Réponse + citations + liens]
    end
    IDX --> KNN
```

## 2. Composants

| Composant | Fichier | Rôle |
| --- | --- | --- |
| Extraction | `extraction.py` | Lecture S3 paginée, détection du type, extraction, nettoyage, métadonnées (nom, date) |
| Découpage | `chunking.py` | Découpage récursif respectant la structure (titres, paragraphes, phrases) |
| Embeddings | `embeddings.py` | Appel `InvokeModel` Titan V2 (vecteurs normalisés, 1024 dimensions) |
| Base vectorielle | `vector_store.py` | Création d'index, `_bulk`, requête k-NN, gestion des erreurs transitoires |
| Génération | `generator.py` | Prompt système strict, historique de conversation, appel `Converse`, citations |
| Orchestration | `rag.py` | `RagService` : retrieval → génération, filtrage par score, URL présignées |
| Ingestion | `ingest.py` | Pipeline document par document, lots de 50 chunks, rapport final |
| API | `api.py` | FastAPI, validation Pydantic, mapping des erreurs (503 / 504), logs de latence |
| UI | `frontend/app.py` | Chat Streamlit, historique en session, affichage des sources |

Les composants reçoivent leurs clients AWS par injection de dépendances (`factory.py`). Les tests
remplacent ces clients par des doublures : toute la logique est testée sans compte AWS.

## 3. Choix techniques

### Embeddings : Titan Text Embeddings V2, 1024 dimensions
Le cahier des charges impose Titan. La V2 accepte 8 000 tokens en entrée et produit des vecteurs
**normalisés** ; 1024 est la dimension la plus précise des trois proposées (256 / 512 / 1024).
La même instance d'`TitanEmbedder` sert à l'ingestion et aux requêtes (critère US 3.1).

### Index k-NN : HNSW, moteur faiss, distance L2
HNSW offre une recherche approximative en temps logarithmique. Les vecteurs étant normalisés,
la distance L2 donne le même classement que la similarité cosinus. Le score renvoyé par
OpenSearch vaut `1 / (1 + d²)` (entre 0 et 1) et peut être filtré via `MIN_SCORE`.

L'index est créé par l'application (`ensure_index`) et non par Terraform, pour que la dimension
du mapping reste à côté du code qui produit les vecteurs. Terraform crée la collection et ses
politiques d'accès.

### Découpage : ~800 tokens, chevauchement de 10 %
800 tokens se situent au centre de la fourchette demandée (500–1000). Le texte est d'abord coupé
en petits morceaux selon la structure (titres Markdown, paragraphes, lignes, phrases, mots), puis
regroupé ; chaque chunk reprend les ~80 derniers tokens du précédent. Un titre ferme le chunk
courant s'il est déjà rempli à 60 %, pour éviter de mélanger deux sections.

Le tokenizer de Titan n'étant pas public, le nombre de tokens est estimé à 4 caractères par
token, ce qui suffit pour dimensionner les chunks.

### Génération : Claude 3 Haiku via l'API Converse
Haiku est rapide et peu coûteux, ce qui convient à un assistant interactif ; Sonnet peut être
choisi via `GENERATION_MODEL_ID`. L'API `Converse` est commune à tous les modèles Bedrock : changer
de modèle ne demande aucune modification du code.

### Déploiement : ECS Fargate plutôt qu'App Runner
Streamlit communique avec le navigateur par WebSocket, ce qu'App Runner ne prend pas en charge.
Un Application Load Balancer devant ECS Fargate le permet. Une seule tâche contient les deux
conteneurs (UI et API) ; l'ALB route `/api/*` vers l'API et le reste vers l'UI.

## 4. Traitement des bugs anticipés

| Bug | Mesures mises en place | Code |
| --- | --- | --- |
| **1. Hallucinations** | Prompt système : réponse *uniquement* depuis le contexte, phrase imposée « Je ne dispose pas de cette information… » sinon ; température 0 ; aucun appel au LLM si la recherche ne renvoie rien ; extraits balisés comme données (protection contre l'injection de prompt) ; citations `[n]` obligatoires et vérifiées | `generator.py`, `rag.py` |
| **2. Timeouts OpenSearch** | Timeout client explicite (30 s) ; retry avec backoff exponentiel + jitter sur timeout, erreurs de connexion, 429 et 5xx ; erreurs non transitoires non rejouées ; HTTP 504 propre si l'échec persiste ; `standby_replicas` / OCU ajustables dans Terraform | `vector_store.py`, `resilience.py`, `api.py` |
| **3. Formatage PDF** | `pdfplumber` au lieu de PyPDF2 : détection des tableaux, retrait de leur texte du flux, réinjection en tableaux Markdown ; même traitement des tableaux et titres DOCX ; blocs de code préservés au nettoyage | `extraction.py` |

Pour des PDF scannés ou à mise en page très complexe, l'étape suivante serait Amazon Textract
(`AnalyzeDocument` avec `TABLES`) derrière la même fonction `extract_pdf`.

## 5. Sécurité

- **IAM au moindre privilège** : le rôle de l'API ne peut que *lire* l'index et invoquer les deux
  modèles ; seul le rôle d'ingestion peut écrire. Aucune clé d'accès longue durée.
- **OpenSearch Serverless** : chaque requête est signée SigV4 ; la politique d'accès aux données
  liste nommément les rôles autorisés. Chiffrement au repos par clé AWS.
- **S3** : bucket privé (Block Public Access), versionné, chiffré ; les liens vers les sources sont
  des URL présignées valables 1 heure.
- **Réseau** : l'ALB n'accepte que les plages IP de `allowed_cidrs` ; les tâches n'acceptent que le
  trafic de l'ALB. L'application n'a pas d'authentification (RBAC hors périmètre), d'où cette
  restriction.
- **Conteneurs** : utilisateur non root, scan des images à l'envoi dans ECR.

## 6. Limites connues et évolutions

| Limite | Évolution possible |
| --- | --- |
| Pas d'authentification | Amazon Cognito devant l'ALB (action `authenticate-cognito`) |
| HTTP sans TLS | Certificat ACM + listener HTTPS (nécessite un nom de domaine) |
| Ré-ingestion = recréation complète de l'index (les collections vectorielles n'acceptent pas d'ID personnalisés) | Ingestion incrémentale par suppression ciblée des chunks d'un document modifié |
| Ingestion manuelle | Déclenchement automatique par événement S3 → EventBridge → tâche ECS |
| Nombre de tokens estimé | Compter précisément via le champ `inputTextTokenCount` renvoyé par Titan |
| Recherche purement vectorielle | Recherche hybride (k-NN + BM25) pour les sigles et identifiants exacts |
| Pas d'évaluation automatique de la qualité | Jeu de questions de référence + métriques (RAGAS, Bedrock Evaluations) |

## 7. Coûts (ordre de grandeur, us-east-1)

| Service | Coût indicatif |
| --- | --- |
| OpenSearch Serverless (standby désactivé) | ~175 $/mois (facturé même sans trafic) |
| ECS Fargate (1 vCPU, 2 Go, 24 h/24) | ~36 $/mois |
| Application Load Balancer | ~18 $/mois |
| Bedrock (Titan + Claude 3 Haiku) | quelques centimes pour des centaines de questions |

Vérifier les tarifs à jour sur les pages de tarification AWS. Détruire l'environnement après usage
avec `terraform destroy`.
