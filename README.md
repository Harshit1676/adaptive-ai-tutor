# Adaptive AI Tutor

Upload study notes, ask questions with page citations, generate quizzes, and track your progress. The frontend uses Next.js and the backend uses FastAPI, Qdrant, and OpenRouter.

## Run locally on Windows

Install Node.js 20.9 or later and Python 3.11. From the repository root:

```powershell
npm ci
py -3.11 -m venv backend/venv
backend/venv/Scripts/python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
backend/venv/Scripts/python.exe -m pip install -r backend/requirements.txt
Copy-Item backend/.env.example backend/.env
```

If you already have `backend/.env`, keep it and add any missing settings from the example. Set `OPENROUTER_API_KEY` in that file. For logins that survive a backend restart, set `JWT_SECRET` to a random value of at least 32 characters. Generate one with `py -3.11 -c "import secrets; print(secrets.token_urlsafe(48))"`.

Run `start.bat` and open [localhost:3000](http://localhost:3000). The backend health check is at [localhost:8000/api/health](http://localhost:8000/api/health). The first document may take longer while the embedding model downloads and loads.

In Chat, select an indexed document to ask a question about it and see its citation, including in **Normal** mode. Normal mode without a selected document is for general chat. Use **Revision** for concise study notes. The backend uses vector search by default. If you have cached the cross encoder and want to compare ranking quality, set `ENABLE_RERANKING=true`. Set `ENABLE_QUERY_REWRITE=true` to use an additional model request for follow-up retrieval queries.

## Learn the embedding flow

Set `EMBEDDING_PROVIDER=openrouter` in `backend/.env` and restart the API to use OpenAI's [text-embedding-3-small](https://openrouter.ai/openai/text-embedding-3-small) through the existing OpenRouter key. This sends text from new uploads and questions about those uploads to the embedding provider and uses your OpenRouter credits. The default `EMBEDDING_PROVIDER=local` uses MiniLM for new uploads.

- [embedding_service.py](backend/app/services/embedding_service.py) configures LangChain's `OpenAIEmbeddings`. `embed_documents()` converts a batch of text chunks into vectors. `embed_query()` converts a question into a compatible search vector.
- [document_service.py](backend/app/services/document_service.py) stores each batch in Qdrant together with its document ID and page number.
- [rag_service.py](backend/app/services/rag_service.py) embeds the query with the same model used for each selected document. Qdrant searches only the chosen documents so the tutor can cite their pages.

Each embedding model has its own Qdrant collection. Existing documents stay on their current model when you switch the setting. Embed only synthetic notes when comparing providers so you can measure cold startup, batch indexing time, and query latency independently.

## Deploy

1. Host the FastAPI backend behind HTTPS. Set a stable `JWT_SECRET`, the AI provider key, and `CORS_ORIGINS` to the frontend's exact HTTPS origin. Put a request limit on public AI and upload routes before offering open sign-ups.
2. Use PostgreSQL, a Qdrant server, and a persistent volume for `UPLOAD_DIR`. The example in `backend/docker-compose.yml` runs these services on one host. Set `POSTGRES_PASSWORD` to a random URL-safe value and run `docker compose up -d --build` from `backend`. The API port is bound to the host loopback for an HTTPS reverse proxy. Forward the chat response without buffering to preserve streaming.
3. Set `NEXT_PUBLIC_API_BASE_URL` to the backend's public HTTPS URL ending in `/api` **before** building the Next.js frontend. Run `npm run build`, then serve with `npm start` or a Next.js host.
4. Use one backend process with persistent files until you configure an external job queue. The app indexes files in the serving process, so a restart can interrupt in-flight uploads.
5. Use a clean database and upload directory. Before publishing the repository, review any PDFs, databases, and vector store data already tracked in Git. The backend image copies application code only.

After deployment, register a test account, upload a synthetic note, ask for a cited answer in Revision, submit a quiz, and check the progress page.
