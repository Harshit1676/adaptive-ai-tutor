# 13. Future Scope

While the current implementation of the Adaptive AI Tutor is robust, several avenues exist for future enhancement.

## 1. Multi-Modal Processing
Currently, the system extracts text from PDFs and DOCX files. Future versions will integrate Vision-Language Models (VLMs) to process charts, graphs, and images embedded within those PDFs. This would allow a student to ask, "Explain the trend in the graph on page 5."

## 2. Local LLM Integration
To completely remove the dependency on the Groq API and ensure 100% data privacy and offline capability, future iterations could integrate local models via `Ollama` or `vLLM` (e.g., running `Llama-3-8B-Instruct` locally), provided the host machine has sufficient GPU resources.

## 3. Agentic Capabilities
Transitioning from a pure RAG pipeline to an Agent-based architecture. If a user's question cannot be answered by the uploaded documents, an Agent could be granted tools to browse the web, execute code to calculate a math problem, or query external databases.

## 4. Advanced RAG Techniques
- **Graph RAG:** Utilizing Knowledge Graphs to map relationships between concepts across different documents, improving the ability to answer complex, multi-hop reasoning questions.
- **Dynamic Chunking:** Moving beyond fixed 512-token chunks to semantic chunking (breaking chunks naturally at the end of paragraphs or sections).

## 5. Collaborative Classrooms
Scaling the single-user architecture to a multi-tenant cloud application where a teacher can create a "Workspace," upload the curriculum, and invite a class of 30 students to interact with the Tutor, while the teacher views global analytics on which concepts the class is struggling with the most.
