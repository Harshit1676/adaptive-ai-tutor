# 06. File Explanation

The project is structured as a monorepo containing both the Next.js frontend and the FastAPI backend.

## Root Directory

- `docker-compose.yml`: Defines the infrastructure services (PostgreSQL, Qdrant, Redis) required to run the application locally.
- `package.json` & `package-lock.json`: Manage the frontend Node.js dependencies.
- `README.md`: The primary entry point documentation.

## Frontend (`/app`, `/components`, `/lib`)

- `app/`: Next.js App Router directory. Contains the main pages (`page.tsx`, `layout.tsx`) and API routes.
- `components/`: Reusable React components (e.g., UI elements, Chat Interfaces, Document Uploaders) built with TailwindCSS and `lucide-react` icons.
- `lib/`: Utility functions for the frontend, such as API client configurations.
- `next.config.ts`: Next.js configuration file.

## Backend (`/backend`)

- `requirements.txt`: Python package dependencies (FastAPI, SQLAlchemy, Qdrant-client, etc.).
- `Dockerfile`: Instructions to build the backend container image.
- `app/main.py`: The entry point for the FastAPI application, defining the core API router.
- `app/api/`: Contains the route definitions (`/documents`, `/chat`, `/quiz`, `/progress`).
- `app/services/`: The core business logic resides here.
  - `rag_service.py`: Orchestrates the retrieval, reranking, and generation pipeline.
  - `document_service.py`: Handles file parsing (`PyMuPDF`) and chunking logic.
  - `quiz_service.py`: Manages the prompt engineering to generate quizzes from context.
- `app/models/`: SQLAlchemy ORM definitions for PostgreSQL (Users, Documents, Chat History).
- `app/core/`: Configuration (Pydantic Settings) and database connection setup.
- `alembic/`: Database migration scripts.

## Scripts
- `start.bat` / `start.sh`: Convenience scripts to spin up the local development environment easily.
