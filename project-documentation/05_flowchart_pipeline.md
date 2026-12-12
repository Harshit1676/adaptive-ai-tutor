# 05. Flowchart & Pipeline

The system relies on two primary data pipelines: **Document Ingestion** and **RAG Query Processing**.

## 1. Document Ingestion Pipeline

When a user uploads a document, the system must process it so it is searchable.

```text
[User Uploads PDF/DOCX]
          │
          ▼
[Document Service]
  ├── Extracts Raw Text (PyMuPDF / python-docx)
  └── Cleans Text (Removes excessive whitespace)
          │
          ▼
[Chunking Engine]
  ├── Applies Structure-Aware Chunking
  ├── Size: 512 Tokens
  └── Overlap: 50 Tokens (maintains context between chunks)
          │
          ▼
[Embedding Generation]
  ├── sentence-transformers (e.g., text-embedding-3-large)
  └── Converts text chunks into High-Dimensional Vectors
          │
          ▼
[Vector Database Storage]
  ├── Inserts Vectors into Qdrant
  └── Attaches Metadata (Doc ID, Page Num, Source File)
          │
          ▼
[PostgreSQL Update]
  └── Saves Document Metadata to Relational DB for UI listing
```

## 2. RAG Query Pipeline (The Chat Flow)

When a user asks a question, the system must retrieve the right information and generate an answer.

```text
[User Submits Question in Chat]
          │
          ▼
[Query Rewriting (Optional but crucial for follow-ups)]
  ├── LLM analyzes chat history
  └── Converts "What is its purpose?" to "What is the purpose of Mitochondria?"
          │
          ▼
[Query Embedding]
  └── sentence-transformers converts the rewritten query to a vector
          │
          ▼
[Initial Vector Search (Qdrant)]
  ├── Performs Cosine Similarity Search
  └── Retrieves Top-15 most mathematically similar chunks
          │
          ▼
[Cross-Encoder Reranking]
  ├── sentence-transformers (Cross-Encoder) evaluates query + chunk pairs
  ├── Re-orders results based on deep semantic relevance
  └── Keeps only the Top-5 best chunks
          │
          ▼
[Confidence Check]
  ├── Are the top scores above the Confidence Threshold (e.g., 0.3)?
  ├── NO: Return "I cannot answer this based on the provided documents."
  └── YES: Proceed to generation
          │
          ▼
[LLM Generation (Groq API)]
  ├── Prompt constructed: System Instructions + Top-5 Chunks + User Query
  └── Instructed to ONLY use the provided chunks and provide citations
          │
          ▼
[Response Delivered to User UI]
```
