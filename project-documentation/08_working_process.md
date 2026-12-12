# 08. Working Process

The following steps outline how a user interacts with the system, from starting a session to taking an assessment.

## Phase 1: Knowledge Ingestion
1. **Upload:** The user navigates to the UI and uploads study materials (PDF or DOCX).
2. **Processing:** The frontend sends the file to the FastAPI backend via `/api/documents/upload`.
3. **Extraction & Chunking:** The `document_service.py` extracts the text and breaks it into overlapping 512-token chunks.
4. **Vectorization:** The backend generates mathematical representations (embeddings) of these chunks and saves them in Qdrant. The document metadata is saved in PostgreSQL.
5. **Confirmation:** The UI updates to show the document is "Ready."

## Phase 2: Active Learning (Chat)
1. **Query:** The user types a question in the chat interface.
2. **Retrieval:** The backend intercepts the query, converts it to an embedding, and asks Qdrant: *"Find the 15 chunks of text most mathematically similar to this question."*
3. **Refinement:** The backend uses a Cross-Encoder to evaluate those 15 chunks, throwing away the irrelevant ones and keeping only the absolute best 5 (Reranking).
4. **Generation:** The top 5 text chunks are bundled with the user's question and sent to the Groq LLM with strict instructions: *"Answer the user using ONLY this provided context."*
5. **Response:** The LLM generates the answer, which is streamed back to the Next.js frontend and rendered beautifully using Markdown.

## Phase 3: Assessment
1. **Quiz Request:** The user clicks "Generate Quiz" for a specific topic or document.
2. **Context Gathering:** The backend retrieves relevant chunks regarding that topic.
3. **Prompting:** The LLM is prompted to act as an examiner and generate multiple-choice questions based *only* on the retrieved chunks.
4. **Testing:** The user takes the quiz in the Next.js UI.
5. **Analytics:** Once submitted, the results are saved to PostgreSQL via `/api/quiz/submit`, and the user's progress dashboard is updated to reflect their score and areas needing improvement.
