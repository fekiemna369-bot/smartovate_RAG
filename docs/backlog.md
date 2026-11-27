# Traçabilité du backlog

Correspondance entre le cahier fonctionnel (user stories, critères d'acceptation, bugs
anticipés) et l'implémentation.

## Epic 1 — Ingestion et traitement des données (Sprint 1)

### US 1.1 — Extraction du texte des documents

| Critère d'acceptation | Implémentation | Test |
| --- | --- | --- |
| Lecture de fichiers PDF et DOCX depuis un bucket S3 | `extraction.iter_s3_documents`, `extract_pdf`, `extract_docx` | `test_iter_s3_documents`, `test_parse_pdf`, `test_parse_docx_renders_headings_and_tables` |
| Texte nettoyé (caractères spéciaux, sauts de ligne) | `extraction.clean_text` | `test_clean_text_*` |
| Métadonnées conservées (nom du fichier, date) | `RawDocument` / `Document` (`filename`, `last_modified`, `source`) | `test_parse_markdown_keeps_metadata` |

### US 1.2 — Découpage et vectorisation

| Critère d'acceptation | Implémentation | Test |
| --- | --- | --- |
| Chunks de 500 à 1000 tokens, chevauchement de 10 % | `chunking.split_text` (800 tokens, 80 de chevauchement) | `test_chunks_respect_size_and_keep_metadata`, `test_consecutive_chunks_overlap_by_about_ten_percent` |
| Appel de Titan Embeddings via Bedrock | `embeddings.TitanEmbedder.embed` | `test_embedder_sends_titan_v2_payload` |
| Gestion des erreurs de rate limiting | `resilience.make_retrying` (backoff exponentiel) + mode `adaptive` de botocore | `test_embedder_retries_on_throttling`, `test_embedder_gives_up_after_max_attempts` |

## Epic 2 — Base vectorielle (Sprint 2)

### US 2.1 — Configuration d'OpenSearch Serverless

| Critère d'acceptation | Implémentation | Test |
| --- | --- | --- |
| Infrastructure définie en IaC | `infra/terraform/opensearch.tf` | `terraform validate` (CI) |
| Index k-NN de la dimension de Titan | `vector_store.build_index_body(1024)`, `ensure_index` | `test_index_body_matches_titan_dimension`, `test_ensure_index_creates_only_once` |
| Data Access Policies pour le backend | `aws_opensearchserverless_access_policy.data` (API en lecture, ingestion en écriture) | — |

### US 2.2 — Indexation des documents vectorisés

| Critère d'acceptation | Implémentation | Test |
| --- | --- | --- |
| Script Python d'insertion en masse | `python -m smartovate_rag.ingest`, `OpenSearchVectorStore.bulk_index` (API `_bulk`) | `test_bulk_index_counts_documents_in_batches` |
| Chaque entrée : vecteur, texte, chemin source | `Chunk.to_index_document` | idem |
| Logs : nombre de documents indexés et échecs | `BulkResult`, `IngestionReport.log_summary` | `test_bulk_index_counts_rejected_documents`, `test_ingestion_pipeline_end_to_end` |

## Epic 3 — Moteur RAG (Sprint 3)

### US 3.1 — Recherche sémantique

| Critère d'acceptation | Implémentation | Test |
| --- | --- | --- |
| Question vectorisée avec le même modèle | `RagService.retrieve` réutilise `TitanEmbedder` | `test_answer_uses_claude_with_temperature_zero` |
| Requête k-NN Top-K (5) | `vector_store.build_knn_query`, `search` | `test_knn_query_excludes_vector_from_response` |
| Retour des textes et des sources | `RetrievedChunk`, route `/api/search` | `test_search_returns_chunks_with_sources`, `test_search_returns_top_k` |

### US 3.2 — Génération de la réponse

| Critère d'acceptation | Implémentation | Test |
| --- | --- | --- |
| Prompt avec question + contexte | `generator.build_user_message` | `test_prompt_contains_numbered_context_and_question` |
| Appel de Claude 3 via Bedrock | `ClaudeGenerator.generate` (API Converse) | `test_answer_uses_claude_with_temperature_zero` |
| Citation explicite des sources | règle 2 du `SYSTEM_PROMPT`, `extract_citations`, `SourceReference.cited` | `test_extract_citations` |
| « Je ne sais pas » si l'information est absente | règle 3 du `SYSTEM_PROMPT`, court-circuit sans contexte | `test_no_context_means_no_llm_call`, `test_model_saying_it_does_not_know_cites_nothing` |

## Epic 4 — Interface et finalisation (Sprint 4)

### US 4.1 — Interface chatbot web

| Critère d'acceptation | Implémentation |
| --- | --- |
| Interface Streamlit connectée à l'API | `frontend/app.py` (appel `POST /api/chat`) |
| Historique maintenu pendant la session | `st.session_state.messages`, envoyé à l'API pour les questions de suivi |
| Réponse + liens vers les documents sources | `render_sources` (URL S3 présignées) |

### US 4.2 — Déploiement et documentation

| Critère d'acceptation | Implémentation |
| --- | --- |
| Application déployée (ECS / App Runner) | ECS Fargate + ALB : `infra/terraform/ecs.tf`, `scripts/deploy.sh` (App Runner écarté : pas de WebSocket) |
| README : architecture, prérequis, commandes | `README.md`, `docs/architecture.md`, `docs/deploiement.md` |
| Code commenté, conforme PEP 8 | docstrings de chaque module ; `ruff check` (règles E, W, F, I, N, B) en CI |

## Bugs anticipés

| Bug | Correctif | Test |
| --- | --- | --- |
| 1 — Hallucination malgré le contexte | Prompt strict, phrase de refus imposée, température 0, pas d'appel sans contexte | `test_system_prompt_forbids_answers_outside_context`, `test_no_context_means_no_llm_call` |
| 2 — Timeouts OpenSearch (HTTP 504) | Timeout client, retry avec backoff exponentiel, 504 propre, OCU via Terraform | `test_search_retries_timeouts_with_backoff`, `test_search_raises_504_error_after_retries`, `test_opensearch_timeout_maps_to_504` |
| 3 — Perte de formatage PDF | `pdfplumber` + tableaux en Markdown (au lieu de PyPDF2) | `test_table_to_markdown_pads_rows_and_escapes_pipes`, `test_parse_pdf` |
