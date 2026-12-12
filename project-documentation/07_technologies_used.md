# 07. Technologies Used

The Adaptive AI Tutor leverages a modern, robust, and scalable technology stack.

## Frontend Stack

- **Framework:** Next.js 16 (App Router)
- **UI Library:** React 19
- **Styling:** TailwindCSS 4
- **Language:** TypeScript
- **Icons:** `lucide-react`
- **Markdown Rendering:** `react-markdown` (paired with `remark-math` and `rehype-katex` to properly render complex AI outputs, including mathematical formulas).

## Backend Stack

- **Framework:** FastAPI (High performance, async-native Python framework)
- **Server:** Uvicorn
- **Language:** Python 3.11+
- **Database ORM:** SQLAlchemy
- **Database Migrations:** Alembic

## Core Databases

- **Relational Database:** PostgreSQL 15 (Stores user data, metadata, history)
- **Vector Database:** Qdrant (Specifically designed for fast, high-dimensional vector similarity search)
- **Caching & Queuing:** Redis 7 (Used for performance optimization and background tasks)

## Machine Learning & AI

- **LLM Provider:** Groq API (Utilizing the blazing fast `llama3-8b-8192` model for text generation)
- **Embeddings Model:** `sentence-transformers` (Local embedding generation, specifically `text-embedding-3-large` equivalent models)
- **Document Parsing:**
  - `PyMuPDF` (For highly accurate PDF text extraction)
  - `python-docx` (For Word Document extraction)

## Infrastructure & DevOps

- **Containerization:** Docker & Docker Compose (To ensure parity across development and production environments)
