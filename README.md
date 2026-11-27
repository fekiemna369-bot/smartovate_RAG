# Smartovate RAG — Assistant de connaissances interne

Système de **Retrieval-Augmented Generation (RAG)** permettant aux consultants de Smartovate Ltd
d'interroger la base documentaire interne (procédures, bonnes pratiques, retours d'expérience)
en langage naturel. Chaque réponse cite ses sources.

| Brique | Technologie |
| --- | --- |
| Génération | Amazon Bedrock — Anthropic Claude 3 Haiku (Converse API, température 0) |
| Vectorisation | Amazon Titan Text Embeddings V2 (1024 dimensions) |
| Base vectorielle | Amazon OpenSearch Serverless (collection *Vector search*, index k-NN HNSW) |
| Backend | Python 3.12, FastAPI, LangChain text splitters |
| Frontend | Streamlit |
| Infrastructure as Code | Terraform (S3, OpenSearch Serverless, IAM, ECR, ECS Fargate, ALB) |
| Qualité | pytest (47 tests), ruff (PEP 8), GitHub Actions |

## Architecture

```mermaid
flowchart LR
    U[Consultant] -->|HTTP| ALB[Application Load Balancer]
    subgraph ECS[ECS Fargate - tâche applicative]
        UI[Streamlit :8501]
        API[FastAPI :8000]
    end
    ALB -->|/*| UI
    ALB -->|/api/*| API
    UI -->|localhost| API
    API -->|1. embedding question| BR[(Amazon Bedrock)]
    API -->|2. requête k-NN| OS[(OpenSearch Serverless)]
    API -->|3. génération Claude 3| BR
    API -->|liens présignés| S3[(S3 documents)]

    subgraph ING[Ingestion - tâche ECS ponctuelle]
        I[smartovate_rag.ingest]
    end
    S3 -->|PDF / DOCX / MD| I
    I -->|embeddings Titan| BR
    I -->|_bulk| OS
```

Détails : [docs/architecture.md](docs/architecture.md) — Diagrammes UML : [docs/uml](docs/uml/README.md).

## Structure du dépôt

```
src/smartovate_rag/
  extraction.py     US 1.1  lecture S3, extraction PDF/DOCX/MD, nettoyage, tableaux -> Markdown
  chunking.py       US 1.2  découpage ~800 tokens, chevauchement 10 %
  embeddings.py     US 1.2  Titan Embeddings + retry sur throttling
  vector_store.py   US 2.1/2.2/3.1  index k-NN, bulk insert, recherche, retry/backoff
  generator.py      US 3.2  prompt anti-hallucination, appel Claude 3, citations
  rag.py            orchestration retrieval + génération, liens sources
  ingest.py         pipeline + CLI d'ingestion avec rapport
  api.py            API FastAPI (/api/health, /api/search, /api/chat)
frontend/app.py     US 4.1  chatbot Streamlit
infra/terraform/    US 2.1/4.2  infrastructure AWS
docker/             images API et UI
tests/              tests unitaires (AWS simulé, aucun coût)
docs/               architecture, déploiement, backlog, UML
sample_docs/        corpus de démonstration (documents fictifs)
```

## Démarrage rapide

### 1. Tests (sans compte AWS)

```bash
python -m venv .venv
.venv/Scripts/activate          # Windows  (Linux/macOS : source .venv/bin/activate)
pip install -r requirements-dev.txt
pytest                          # 47 tests
ruff check src tests frontend   # conformité PEP 8
```

### 2. Déploiement sur AWS

Prérequis : compte AWS, AWS CLI configurée, Terraform ≥ 1.5, Docker, et l'accès aux modèles
*Titan Text Embeddings V2* et *Claude 3 Haiku* activé dans la console Bedrock.

```bash
cp infra/terraform/terraform.tfvars.example infra/terraform/terraform.tfvars   # renseigner allowed_cidrs
./scripts/deploy.sh                                       # build, push ECR, terraform apply
aws s3 sync sample_docs s3://$(terraform -chdir=infra/terraform output -raw documents_bucket)/
eval "$(terraform -chdir=infra/terraform output -raw ingest_command)"          # ingestion
```

L'URL du chatbot est affichée par `terraform output app_url`. Guide complet, vérifications et
dépannage : [docs/deploiement.md](docs/deploiement.md).

> ⚠️ **Coûts** : OpenSearch Serverless est facturé à l'heure même sans trafic (de l'ordre de
> 175 $/mois avec `standby_replicas = DISABLED`). Pensez à `terraform destroy` après la démonstration.

### 3. Exécution locale contre AWS

```bash
cp .env.example .env            # renseigner les valeurs issues de `terraform output`
docker compose up --build       # UI : http://localhost:8501 — API : http://localhost:8000/api/docs
```

Sans Docker : `uvicorn smartovate_rag.api:app --app-dir src` puis `streamlit run frontend/app.py`.

## API

| Méthode | Route | Description |
| --- | --- | --- |
| GET | `/api/health` | Sonde de vie (aucun appel AWS) |
| POST | `/api/search` | Recherche sémantique seule : `{"question": "...", "top_k": 5}` |
| POST | `/api/chat` | Réponse RAG : `{"question": "...", "history": [...], "top_k": 5}` |

Documentation interactive (Swagger) : `/api/docs`. Codes d'erreur : `504` si OpenSearch ne répond
pas après les tentatives, `503` si Bedrock limite le débit, `422` si la requête est invalide.

## Correspondance avec le cahier des charges

Chaque user story et chaque bug anticipé est relié au code et aux tests dans
[docs/backlog.md](docs/backlog.md).

## Corpus de démonstration

`sample_docs/` contient quatre documents **fictifs** (procédure d'incidents, onboarding, bonnes
pratiques Landing Zone, retour d'expérience de migration) servant à tester le système. Questions
d'exemple :

- « Quel est le délai de prise en charge d'un incident P1 ? »
- « Quelles SCP recommande-t-on dans une Landing Zone ? »
- « Quelles difficultés a-t-on rencontrées lors de la migration du client retail ? »
- « Quel est le prix du Bitcoin ? » → le système répond qu'il ne dispose pas de l'information.
