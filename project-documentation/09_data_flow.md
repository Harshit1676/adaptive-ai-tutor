# 09. Data Flow

Understanding the data flow is critical for diagnosing issues and understanding system security.

## 1. Document Upload Flow
- `Client Browser` -> `FormData (File)` -> `Next.js API Route (Optional proxy)` -> `FastAPI /api/documents/upload`
- `FastAPI` -> `RAM (Temporary storage during parsing)`
- `Parsed Text` -> `sentence-transformers` -> `Vector Embeddings`
- `Vector Embeddings` -> `HTTP API` -> `Qdrant Storage (Disk/RAM)`
- `Document Metadata` -> `SQLAlchemy` -> `PostgreSQL (Disk)`

## 2. Chat Query Flow
- `User Input String` -> `Next.js UI` -> `JSON Payload` -> `FastAPI /api/chat`
- `FastAPI` -> `PostgreSQL` (Fetch previous chat history for context)
- `FastAPI` -> `sentence-transformers` (Convert Query to Vector)
- `Query Vector` -> `Qdrant` (Cosine Similarity Search)
- `Qdrant` -> `FastAPI` (Returns Top-15 Context Chunks)
- `FastAPI` -> `Cross-Encoder Model` (Reranks to Top-5)
- `Top-5 Chunks + System Prompt + Query` -> `HTTPS Request` -> `Groq API`
- `Groq API` -> `Streaming Text Response` -> `FastAPI` -> `Next.js UI` -> `User Screen`

## Security and Privacy Considerations
- **Local Embeddings:** The actual text of the user's documents is processed locally to generate vectors. The full documents are never sent to a third-party API.
- **LLM Transmission:** Only the specific, small *chunks* of text required to answer a specific question are sent to the Groq API, minimizing data exposure.
- **Database Isolation:** PostgreSQL, Qdrant, and Redis run in isolated Docker containers, inaccessible from the public web, communicating only via internal Docker networks.
