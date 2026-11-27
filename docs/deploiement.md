# Guide de déploiement

## 1. Prérequis

| Outil | Version | Vérification |
| --- | --- | --- |
| Compte AWS avec droits administrateur sur l'environnement de dev | — | `aws sts get-caller-identity` |
| AWS CLI | v2 | `aws --version` |
| Terraform | ≥ 1.5 | `terraform -version` |
| Docker | ≥ 24, démon démarré | `docker info` |
| Python | ≥ 3.11 (pour les tests et l'ingestion locale) | `python --version` |

### Activer l'accès aux modèles Bedrock

Dans la console **Amazon Bedrock → Model access** de la région choisie (par défaut `us-east-1`),
demander l'accès à :

- **Amazon — Titan Text Embeddings V2**
- **Anthropic — Claude 3 Haiku** (et éventuellement Claude 3 Sonnet)

Si Claude 3 n'est plus proposé dans le compte, choisir un modèle Claude plus récent et renseigner
son identifiant dans `generation_model_id` (Terraform) / `GENERATION_MODEL_ID` (`.env`). Pour un
modèle accessible uniquement via un *inference profile* (`us.anthropic...`), ajouter l'ARN du
profil aux ressources autorisées dans `infra/terraform/iam.tf`.

## 2. Configuration

```bash
cp infra/terraform/terraform.tfvars.example infra/terraform/terraform.tfvars
```

Renseigner au minimum `allowed_cidrs` avec votre IP publique (`curl https://checkip.amazonaws.com`)
suivie de `/32`. L'application n'a pas d'authentification : ne pas l'ouvrir à `0.0.0.0/0`.

## 3. Déploiement

```bash
./scripts/deploy.sh
```

Le script :

1. initialise Terraform ;
2. crée d'abord les dépôts ECR (les images doivent exister avant la tâche ECS) ;
3. construit les images `api` et `ui` (linux/amd64) et les pousse, étiquetées avec le commit Git ;
4. applique toute l'infrastructure : S3, OpenSearch Serverless (collection + politiques), IAM,
   ECS Fargate, ALB, CloudWatch Logs.

La création de la collection OpenSearch Serverless prend quelques minutes.

## 4. Ingestion des documents

```bash
cd infra/terraform
aws s3 sync ../../sample_docs s3://$(terraform output -raw documents_bucket)/
eval "$(terraform output -raw ingest_command)"
```

La tâche d'ingestion crée l'index k-NN au premier passage puis indexe les documents. Suivre son
exécution dans CloudWatch Logs, groupe `/ecs/smartovate-rag-dev`, flux `ingest/...`. Exemple de
rapport attendu pour le corpus de démonstration :

```
INFO ... procedure-gestion-incidents.md -> 1 chunks
INFO ... Bulk indexing finished: 4 indexed, 0 failed
INFO ... Ingestion done in 6.2s: 4/4 documents OK, 4 chunks created, 4 indexed, 0 failed
```

Pour réindexer intégralement (après modification de documents), ajouter `--recreate-index` à la
commande du conteneur, ou lancer l'ingestion en local :

```bash
# Votre ARN IAM doit figurer dans ingestion_principal_arns (terraform.tfvars)
cp .env.example .env    # renseigner OPENSEARCH_ENDPOINT, DOCUMENTS_BUCKET...
PYTHONPATH=src python -m smartovate_rag.ingest --source s3 --recreate-index
PYTHONPATH=src python -m smartovate_rag.ingest --source local --path sample_docs
```

## 5. Vérification

```bash
URL=$(terraform -chdir=infra/terraform output -raw app_url)
curl $URL/api/health
curl -X POST $URL/api/chat -H "Content-Type: application/json" \
     -d '{"question": "Quel est le délai de prise en charge d un incident P1 ?"}'
```

Puis ouvrir `$URL` dans le navigateur pour utiliser le chatbot.

## 6. Mise à jour

Relancer `./scripts/deploy.sh` après un commit : de nouvelles images sont construites et ECS
remplace la tâche sans interruption (rolling update).

## 7. Suppression

```bash
terraform -chdir=infra/terraform destroy
```

Le bucket et les dépôts ECR sont configurés pour être supprimés même s'ils ne sont pas vides.

## 8. Dépannage

| Symptôme | Cause probable | Solution |
| --- | --- | --- |
| `AccessDeniedException` sur `InvokeModel` | Accès au modèle non activé dans Bedrock, ou mauvaise région | Activer le modèle dans *Model access* de la même région |
| `403` / `security_exception` OpenSearch | Le rôle ou l'utilisateur n'est pas dans la politique d'accès aux données | Ajouter son ARN à `ingestion_principal_arns`, `terraform apply` |
| `index_not_found_exception` à la première question | L'ingestion n'a pas encore été lancée | Lancer l'ingestion (section 4) |
| HTTP 504 dans le chatbot | OpenSearch lent (démarrage à froid, OCU insuffisants) | Réessayer ; vérifier les OCU dans la console ; augmenter la capacité max |
| HTTP 503 dans le chatbot | Quotas Bedrock atteints (throttling) | Patienter ; demander une hausse de quota *Service Quotas → Bedrock* |
| Cibles de l'ALB *unhealthy* | Image absente de l'ECR ou conteneur qui plante | Consulter les logs CloudWatch `api/...` et `ui/...` |
| Le chatbot répond toujours « Je ne dispose pas de cette information » | Index vide ou documents sans rapport | Vérifier le rapport d'ingestion ; tester `/api/search` pour voir les extraits remontés |
