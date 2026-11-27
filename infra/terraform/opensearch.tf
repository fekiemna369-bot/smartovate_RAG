# US 2.1 — Amazon OpenSearch Serverless vector collection.
#
# The k-NN index itself (mapping with dimension = embedding_dimensions) is
# created by the application (`OpenSearchVectorStore.ensure_index`) during
# the first ingestion, so the mapping lives next to the code that uses it.

resource "aws_opensearchserverless_security_policy" "encryption" {
  name = "${local.collection_name}-enc"
  type = "encryption"
  policy = jsonencode({
    Rules = [{
      ResourceType = "collection"
      Resource     = ["collection/${local.collection_name}"]
    }]
    AWSOwnedKey = true
  })
}

# PoC: public endpoint, but every request must still be SigV4-signed by an
# IAM principal listed in the data access policy below.
resource "aws_opensearchserverless_security_policy" "network" {
  name = "${local.collection_name}-net"
  type = "network"
  policy = jsonencode([{
    Rules = [
      {
        ResourceType = "collection"
        Resource     = ["collection/${local.collection_name}"]
      },
      {
        ResourceType = "dashboard"
        Resource     = ["collection/${local.collection_name}"]
      }
    ]
    AllowFromPublic = true
  }])
}

resource "aws_opensearchserverless_collection" "kb" {
  name             = local.collection_name
  type             = "VECTORSEARCH"
  standby_replicas = var.aoss_standby_replicas
  description      = "Smartovate RAG knowledge base"

  depends_on = [
    aws_opensearchserverless_security_policy.encryption,
    aws_opensearchserverless_security_policy.network,
  ]
}

# Data access policies: the API can only read, the ingestion can write.
resource "aws_opensearchserverless_access_policy" "data" {
  name = "${local.collection_name}-data"
  type = "data"
  policy = jsonencode([
    {
      Description = "API: read-only access to the knowledge base index"
      Rules = [{
        ResourceType = "index"
        Resource     = ["index/${local.collection_name}/*"]
        Permission   = ["aoss:DescribeIndex", "aoss:ReadDocument"]
      }]
      Principal = [aws_iam_role.api_task.arn]
    },
    {
      Description = "Ingestion: create the index and write documents"
      Rules = [
        {
          ResourceType = "index"
          Resource     = ["index/${local.collection_name}/*"]
          Permission = [
            "aoss:CreateIndex",
            "aoss:DeleteIndex",
            "aoss:UpdateIndex",
            "aoss:DescribeIndex",
            "aoss:ReadDocument",
            "aoss:WriteDocument",
          ]
        },
        {
          ResourceType = "collection"
          Resource     = ["collection/${local.collection_name}"]
          Permission = [
            "aoss:CreateCollectionItems",
            "aoss:DescribeCollectionItems",
            "aoss:UpdateCollectionItems",
          ]
        }
      ]
      Principal = concat([aws_iam_role.ingestion_task.arn], var.ingestion_principal_arns)
    }
  ])
}
