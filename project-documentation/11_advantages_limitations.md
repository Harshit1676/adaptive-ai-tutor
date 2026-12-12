# 11. Advantages & Limitations

## Advantages

1. **Elimination of Hallucinations:** By enforcing a strict RAG pipeline, the AI is tethered to the uploaded documents. If the answer is not in the document, it refuses to answer rather than guessing.
2. **Contextual Relevance:** Answers are tailored to the specific curriculum or domain the user cares about, avoiding generic textbook answers.
3. **Data Privacy (Hybrid Approach):** Because document text is chunked and embedded locally using `sentence-transformers`, the entire proprietary document is never sent to a cloud provider. Only the tiny, relevant chunks needed to answer a specific question are transmitted to the Groq LLM.
4. **Active Recall:** The system doesn't just answer questions; the automated quiz generation forces the student to actively test their knowledge, improving retention.
5. **High Performance:** Utilizing Groq for inference provides near-instantaneous text generation, while FastAPI ensures the backend can handle multiple concurrent requests without blocking.

## Limitations

1. **Dependency on External LLM:** While embeddings are local, the system still relies on the Groq API for natural language generation. An internet connection and API credits are required.
2. **Local Processing Overhead:** Extracting text from massive PDFs and calculating vector embeddings locally can be CPU-intensive and slow on older machines lacking dedicated GPUs.
3. **Structural Understanding of PDFs:** While `PyMuPDF` is excellent, highly complex PDFs with multi-column layouts, embedded images, or complex tables can sometimes be parsed incorrectly, leading to messy text chunks.
4. **Context Window Limits:** While the LLM has a large context window, we must artificially limit the number of retrieved chunks (e.g., Top 5) to keep API requests fast and cheap. Highly complex questions requiring synthesis of an entire 500-page book at once are difficult for a standard RAG pipeline.
