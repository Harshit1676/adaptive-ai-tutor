# 14. Viva Questions

Here is a curated list of potential viva (oral examination) questions regarding the Adaptive AI Tutor project, along with expected answers.

### Q1: What is RAG, and why didn't you just fine-tune an LLM?
**Answer:** RAG stands for Retrieval-Augmented Generation. Instead of retraining the model's internal weights (fine-tuning) which is expensive, time-consuming, and hard to update, RAG retrieves relevant information from a database at runtime and provides it to the LLM as context. It is cheaper, prevents hallucinations, allows for real-time document updates, and provides clear source citations.

### Q2: Why did you choose FastAPI for the backend instead of Flask or Django?
**Answer:** FastAPI is built on ASGI (Asynchronous Server Gateway Interface), making it natively asynchronous. This is crucial for an AI application where we make heavy network calls (to the Groq API or Qdrant) and heavy I/O operations. It also automatically generates Swagger/OpenAPI documentation.

### Q3: How does Vector Search work in Qdrant?
**Answer:** We convert text into high-dimensional arrays of numbers (vectors) using an embedding model. Words with similar semantic meanings end up mathematically close to each other in this space. Qdrant performs a "Cosine Similarity" calculation to measure the angle between the user's query vector and the document chunk vectors, returning the closest matches.

### Q4: I see you use both Vector Search and a Cross-Encoder. Why the two-step process?
**Answer:** This is a classic Re-ranking architecture. Standard vector search (Bi-encoder) is very fast, so we use it to search the whole database and get the top 15 results. However, it misses subtle context. A Cross-Encoder is much slower but much more accurate because it feeds both the query and the chunk into the neural network simultaneously. We use it only on those top 15 to re-order them and pick the absolute best 5.

### Q5: How do you prevent the API from hanging when processing large PDFs?
**Answer:** Embedding generation is CPU-blocking. If we ran it directly in a FastAPI route, it would block the event loop, freezing the server for all other users. We utilize `fastapi.concurrency.run_in_threadpool` to offload the heavy `sentence-transformers` tasks to background threads, keeping the server responsive.

### Q6: Why separate the frontend (Next.js) and backend (FastAPI)?
**Answer:** Separation of concerns. Next.js excels at UI, routing, and client-side state management. FastAPI excels at complex Python data science ecosystems, threading, and machine learning model integration. Coupling them would force us to use Next.js server actions for heavy Python tasks, which is inefficient.

### Q7: How are mathematical formulas rendered in the UI?
**Answer:** The Groq LLM outputs math in LaTeX format. On the Next.js frontend, we use `react-markdown` paired with `remark-math` (to parse the math syntax) and `rehype-katex` (to render it beautifully as HTML/CSS equations).
