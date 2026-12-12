# 10. Hardware & Software Integration

## Containerized Deployment
The Adaptive AI Tutor relies heavily on Docker and Docker Compose to ensure a consistent environment from development to production.

### Software Architecture (Docker Compose)
The `docker-compose.yml` orchestrates the core infrastructure:
- **`rag_postgres`**: Runs the `postgres:15-alpine` image. Persistent data mapped to local volumes.
- **`rag_qdrant`**: Runs `qdrant/qdrant:v1.8.0`. Exposes ports `6333` and `6334`.
- **`rag_redis`**: Runs `redis:7-alpine`.

This setup guarantees that the backend FastAPI application can assume standard connection strings (e.g., `redis://localhost:6379`) regardless of the host operating system.

## Hardware Requirements

### Development / Local Environment
Because the system performs local embedding generation and reranking via `sentence-transformers`, hardware specifications matter.

- **CPU:** A modern multi-core CPU (Intel i5/i7 10th gen+, AMD Ryzen 5+) is recommended. The backend utilizes thread pools (`fastapi.concurrency.run_in_threadpool`) to prevent heavy CPU embedding tasks from blocking the ASGI event loop.
- **RAM:** Minimum 8GB. 16GB Recommended. Qdrant holds vectors in memory for fast retrieval, and local machine learning models require RAM when loaded.
- **GPU (Optional but Recommended):** While the system runs fine on CPU, having an NVIDIA GPU (CUDA-compatible) allows PyTorch to offload the embedding calculations, reducing latency from seconds to milliseconds.

### The LLM Exception
Because the heavy lifting of *text generation* is offloaded to the **Groq API** (which uses specialized LPUs in the cloud), the local machine does not need the massive VRAM usually required to run an 8-Billion parameter model like Llama 3. This hybrid approach (local embeddings + cloud generation) optimizes both privacy and hardware costs.
