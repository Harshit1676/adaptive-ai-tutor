"""
RAG (Retrieval-Augmented Generation) Service
Handles query rewriting, vector search, reranking, and response generation
"""
import asyncio
import logging
import re
from sqlalchemy import or_
from app.core.database import SessionLocal
from app.models.document import DocumentChunk
from itertools import zip_longest
from starlette.concurrency import run_in_threadpool
from qdrant_client.models import Filter, FieldCondition, MatchAny, Range
from typing import List, Dict, Any, Optional, AsyncGenerator
from app.core.config import settings
from app.services.llm_client import create_llm_client
from app.services.vector_store import collection_for_provider, vector_store
from app.services.embedding_service import get_embedding_service
from app.core.prompts import NORMAL_DOCUMENT_PROMPT, get_prompt_for_mode
from app.services.topic_service import get_topic_service
from app.services.learning_state_service import get_learning_state_service
from app.services.evaluation_service import get_evaluation_service

logger = logging.getLogger(__name__)
NO_SEARCHABLE_EXCERPTS = "The document is selected, but I could not retrieve any indexed excerpts. Try uploading it again from Documents."

# Global session tracking
_user_sessions = {}


class RAGService:
    """
    Service for RAG-based question answering.
    Implements query rewriting, vector retrieval, reranking, and LLM generation.
    """

    def __init__(self):
        self.client, self.model = create_llm_client()
        self._embedding_service = None
        self.topic_service = get_topic_service()
        self.learning_state_service = get_learning_state_service()
        self.evaluation_service = get_evaluation_service()

    def _get_embedding_service(self):
        """Lazy load embedding service singleton"""
        if self._embedding_service is None:
            self._embedding_service = get_embedding_service()
        return self._embedding_service

    async def _rewrite_query(
        self,
        query: str,
        conversation_history: List[Dict[str, str]]
    ) -> str:
        """
        Rewrite follow-up queries to be standalone using conversation context.
        Example: "What about the second stage?" -> "What is the second stage of cellular respiration?"
        """
        if not conversation_history:
            return query

        if not settings.ENABLE_QUERY_REWRITE:
            last_question = next((m["content"] for m in reversed(conversation_history) if m["role"] == "user"), "")
            if last_question and len(query.split()) <= 6:
                return f"{query} (previous question: {last_question[:300]})"
            return query

        # Build context from conversation
        context = "\n".join([
            f"{msg['role']}: {msg['content']}"
            for msg in conversation_history[-5:]  # Last 5 messages
        ])

        prompt = f"""Given the following conversation and a follow-up question, rewrite the question to be standalone and specific.

Conversation:
{context}

Follow-up: {query}

Standalone question:"""

        response = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": "You are a query rewriter. Rewrite follow-up questions to be standalone and specific, without referring to previous conversation."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=100,
            temperature=0.3
        )

        return response.choices[0].message.content.strip()

    @staticmethod
    def _lookup_courses(query, document):
        """Keep exact identifiers and the rows following a term heading together."""
        codes = set(re.findall(r"\b[A-Z]{2,8}\d{3,5}\b", query.upper()))
        terms = re.findall(r"\b(?:sem(?:ester)?|term)\s*[-:]?\s*(\d{1,2})\b", query, re.I)
        if not (codes or terms) or len(codes) + len(terms) > 10:
            return []
        keys = sorted(codes) + [f"{label} {n}" for n in terms for label in ("Term", "Semester", "Sem")]
        pattern = re.compile(r"\b(?:" + "|".join(map(re.escape, keys)) + r")\b", re.I)
        with SessionLocal() as db:
            scoped = db.query(DocumentChunk).filter(DocumentChunk.document_id == document.id)
            matches = scoped.filter(or_(*(DocumentChunk.content.ilike(f"%{key}%") for key in keys))).order_by(
                DocumentChunk.chunk_index
            ).limit(100).all()
            hits = [row for row in matches if pattern.search(row.content)]
            if not hits or not codes.issubset({m.upper() for row in hits for m in pattern.findall(row.content)}):
                return []
            indices = {row.chunk_index + offset for row in hits[:10] for offset in (0, 1)}
            rows = scoped.filter(DocumentChunk.chunk_index.in_(indices)).order_by(DocumentChunk.chunk_index).all()
            pages = {}
            for row in rows:
                key = row.page_number
                if key not in pages and row not in hits:
                    continue
                if key not in pages:
                    pages[key] = dict(id=row.id, doc_id=document.id, doc_name=document.name,
                                      page=key, score=1.0, content="", exact=True)
                pages[key]["content"] += row.content + "\n"
            return list(pages.values())[:5]

    async def _retrieve(
        self, query: str, documents: List[Any], sequential: bool
    ) -> List[Dict[str, Any]]:
        if not sequential and len(documents) == 1:
            exact = await run_in_threadpool(self._lookup_courses, query, documents[0])
            if exact:
                return exact
        groups: dict[str, list[str]] = {}
        for document in documents:
            groups.setdefault(document.embedding_provider, []).append(document.id)

        async def search(provider: str, ids: list[str]):
            collection = collection_for_provider(provider)
            if sequential:
                return await run_in_threadpool(self._search_sequential, collection, ids)
            embedding = await run_in_threadpool(
                self._get_embedding_service().generate_embedding, query, provider
            )
            return await run_in_threadpool(
                self._search_vectors, collection, embedding, ids, settings.VECTOR_SEARCH_TOP_K
            )

        ranked = await asyncio.gather(*(search(provider, ids) for provider, ids in groups.items()))
        if sequential:
            return sorted((hit for group in ranked for hit in group), key=lambda hit: hit["page"])[:100]
        # Interleave by rank. Raw similarity scores from different models are not comparable.
        return [hit for group in zip_longest(*ranked) for hit in group if hit is not None]

    def _search_vectors(
        self, collection: str, query_embedding: List[float], document_ids: List[str], top_k: int
    ) -> List[Dict[str, Any]]:
        if not document_ids:
            return []
        doc_filter = Filter(must=[
            FieldCondition(key="document_id", match=MatchAny(any=document_ids))
        ])
        with vector_store() as client:
            if not client.collection_exists(collection):
                return []
            points = client.query_points(
                collection, query=query_embedding, query_filter=doc_filter, limit=top_k
            ).points
        return [self._format_hit(point, point.score) for point in points]

    def _search_sequential(
        self, collection: str, document_ids: List[str], start_page: int = 1, pages_to_fetch: int = 2
    ) -> List[Dict[str, Any]]:
        if not document_ids:
            return []
        page_filter = Filter(must=[
            FieldCondition(key="document_id", match=MatchAny(any=document_ids)),
            FieldCondition(key="page_number", range=Range(gte=start_page, lt=start_page + pages_to_fetch)),
        ])
        with vector_store() as client:
            if not client.collection_exists(collection):
                return []
            records, _ = client.scroll(collection, scroll_filter=page_filter, limit=100)
        return sorted((self._format_hit(record, 1.0) for record in records), key=lambda hit: hit["page"])

    @staticmethod
    def _format_hit(hit, score: float) -> Dict[str, Any]:
        payload = hit.payload or {}
        return {
            "id": hit.id,
            "content": payload.get("content", ""),
            "page": payload.get("page_number", 0),
            "doc_id": payload.get("document_id", ""),
            "doc_name": payload.get("document_name", ""),
            "score": score,
        }

    async def _rerank_results(
        self,
        query: str,
        results: List[Dict[str, Any]],
        top_k: int = 5
    ) -> List[Dict[str, Any]]:
        """
        Rerank results using cross-encoder for better relevance.
        Uses sentence-transformers for semantic reranking.
        """
        if results and results[0].get("exact"):
            return results
        if not settings.ENABLE_RERANKING or len(results) < 2:
            return results[:top_k]

        try:
            from app.services.embedding_service import get_embedding_service
            embedding_service = get_embedding_service()

            # Prepare pairs for scoring
            pairs = [
                [query, result["content"]]
                for result in results
            ]

            # Get scores
            scores = await run_in_threadpool(embedding_service.rerank_pairs, pairs)

            # Attach scores and sort
            for i, result in enumerate(results):
                result["rerank_score"] = scores[i]

            # Sort by rerank score and take top_k
            reranked = sorted(results, key=lambda x: x["rerank_score"], reverse=True)
            return reranked[:top_k]

        except ImportError as e:
            logger.warning(f"Cross-encoder not installed, skipping reranking: {e}")
            return results[:top_k]
        except Exception as e:
            logger.error(f"Reranking error: {e}")
            return results[:top_k]

    async def generate_response(
        self,
        query: str,
        documents: List[Any],
        conversation_history: Optional[List[Dict[str, str]]] = None,
        mode: str = "NORMAL",
        user_id: str = None,
        db: Any = None
    ) -> Dict[str, Any]:
        """
        Main RAG pipeline: rewrite query, retrieve context, rerank, and generate response.
        When no documents are supplied, respond without retrieval.
        """


        if not documents:
            text = await self.generate_without_context(query, mode=mode, conversation_history=conversation_history)
            return {"text": text, "sources": []}

        # Step 1: Rewrite query using conversation context
        rewritten_query = await self._rewrite_query(query, conversation_history or [])

        # Step 2: Generate embedding for query

        # Step 3: Search vector database
        document_map = {doc.id: doc for doc in documents}

        SEQUENTIAL_KEYWORDS = [
            "page by page",
            "step by step",
            "from start",
            "from beginning",
            "go through"
        ]
        use_sequential = any(k in query.lower() for k in SEQUENTIAL_KEYWORDS)
        search_results = await self._retrieve(rewritten_query, documents, use_sequential)
        reranked_results = search_results

        if not search_results:
            return {"text": NO_SEARCHABLE_EXCERPTS, "sources": []}

        # Step 4: Rerank results
        if not use_sequential:
            reranked_results = await self._rerank_results(
                rewritten_query,
                search_results,
                top_k=settings.RERANK_TOP_K
            )

        # Step 5: Confidence Threshold Block (Disabled to allow document answers)
        # We disabled the strict logger threshold because cross-encoder logits 
        # range arbitrarily (-10 to 10) causing artificial blocking.

        # Step 6: Build context from chunks
        context_chunks = []
        sources = []

        for result in reranked_results:
            context_chunks.append(f"[{result['doc_name']}, Page {result['page']}] {result['content']}")
            doc_obj = document_map.get(result["doc_id"])
            sources.append({
                "page": result["page"],
                "docId": result["doc_id"],
                "docName": result.get("doc_name", doc_obj.name if doc_obj else "Unknown")
            })

        context = "\n\n---\n\n".join(context_chunks)

        # Detect precise topic
        detected_topic = self.topic_service.detect_topic(query, [r["content"] for r in reranked_results])

        # Retrieve weak topics and evaluate previous answer for adaptive targeting
        weak_topics = []
        suggested_mode = None
        new_conf = None
        exam_state_prompt = ""
        suggest_text = ""
        
        session = _user_sessions.get(user_id, {"topics": [], "exam_history": []}) if user_id else None
        if session and detected_topic and detected_topic not in session["topics"]:
            session["topics"].append(detected_topic)
            if len(session["topics"]) > 5:
                session["topics"].pop(0)
        
        if db and user_id:
            suggested_mode = self.learning_state_service.get_suggested_mode(db, user_id, detected_topic)
            if suggested_mode:
                suggest_text = f"\n\nThe system recommends switching to [{suggested_mode}]. Integrate a smooth, natural-language invitation to switch to this mode at the end of your response."
            
            if mode.upper() in ["REVISION", "EXAM"]:
                weak_topics = self.learning_state_service.get_weak_topics(db, user_id, limit=3)
                
            if mode.upper() in ["TEACHER", "EXAM"] and conversation_history:
                last_msg = conversation_history[-1] if conversation_history else None
                eval_res = await self.evaluation_service.evaluate_answer(query, last_msg.get("content", ""), mode)
                new_conf = self.learning_state_service.update_confidence(db, user_id, detected_topic, eval_res["is_correct"])
                
                if mode.upper() == "EXAM" and session is not None:
                    session["exam_history"].append(eval_res["is_correct"])
                    if len(session["exam_history"]) > 3:
                        session["exam_history"].pop(0)
                        
                    history = session["exam_history"]
                    if len(history) == 3 and all(history):
                        exam_state_prompt = "\nDifficulty: increase (user passed last 3 questions)"
                    elif len(history) == 3 and not any(history):
                        exam_state_prompt = f"\nFocus Topic: {detected_topic}\nDifficulty: decrease (user failed last 3 questions)"
                    else:
                        exam_state_prompt = "\nDifficulty: maintain"

        if user_id:
            _user_sessions[user_id] = session

        weak_topics_text = f"\n\nUser's Weak Topics:\n{', '.join(weak_topics)}\n(Use weak topics only if they are relevant to the current question.)" if weak_topics else ""
        session_topics_text = f"\n\nSession Topics Studied:\n{', '.join(session['topics'])}" if session and session["topics"] else ""

        # Logging
        logger.info(f"[RAG] Mode: {mode} | Retrieval: {'Sequential' if use_sequential else 'Vector'} | Pages: {len(sources)} | Topic: {detected_topic} | Conf: {new_conf} | Diff: {exam_state_prompt.strip()} | Suggest: {suggested_mode}")

        # Step 7: Generate response with LLM
        system_prompt = NORMAL_DOCUMENT_PROMPT if mode.upper() == "NORMAL" else get_prompt_for_mode(mode)
        if use_sequential:
            system_prompt += "\nStay within the scope of the document. You may simplify or rephrase, but do not introduce unrelated concepts."
        if exam_state_prompt:
            system_prompt += f"\n\n## Exam State Memory{exam_state_prompt}"
        if suggest_text:
            system_prompt += suggest_text
        system_prompt += session_topics_text

        user_prompt = f"""Context from documents:
{context}{weak_topics_text}

Question: {query}

Answer:"""

        messages = [{"role": "system", "content": system_prompt}]
        if conversation_history:
            for msg in conversation_history[-5:]:
                messages.append({"role": msg["role"], "content": msg["content"]})
        messages.append({"role": "user", "content": user_prompt})

        response = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            max_tokens=settings.CHAT_MAX_OUTPUT_TOKENS,
            temperature=0.7
        )

        return {
            "text": response.choices[0].message.content,
            "sources": sources,
            "topic": detected_topic,
            "suggest_mode": suggested_mode,
            "confidence_score": new_conf
        }

    async def generate_without_context(self, query: str, mode: str = "NORMAL", conversation_history: Optional[List[Dict[str, str]]] = None) -> str:
        """
        Generate a response when no document context is available.
        Includes a disclaimer about not using uploaded documents.
        """
        base_prompt = get_prompt_for_mode(mode)
        system_prompt = base_prompt + "\n\nIf the user asks an academic question, politely inform them that no documents are available and suggest they upload one to get started."

        messages = [{"role": "system", "content": system_prompt}]
        if conversation_history:
            for msg in conversation_history[-5:]:
                messages.append({"role": msg["role"], "content": msg["content"]})
        messages.append({"role": "user", "content": query})

        response = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            max_tokens=settings.CHAT_MAX_OUTPUT_TOKENS,
            temperature=0.7
        )

        return response.choices[0].message.content

    async def generate_response_stream(
        self,
        query: str,
        documents: List[Any],
        conversation_history: Optional[List[Dict[str, str]]] = None,
        mode: str = "NORMAL",
        user_id: str = None,
        db: Any = None
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Main RAG pipeline with streaming response.
        Yields SSE events for tokens as they are generated.
        Integrates learning state tracking and evaluation.
        When no documents are supplied, stream a reply without retrieval.
        """


        if not documents:
            async for chunk in self.generate_without_context_stream(query, mode=mode, conversation_history=conversation_history):
                yield chunk
            return

        # Step 1: Rewrite query using conversation context
        rewritten_query = await self._rewrite_query(query, conversation_history or [])

        # Step 2: Generate embedding for query

        # Step 3: Search vector database
        document_map = {doc.id: doc for doc in documents}

        SEQUENTIAL_KEYWORDS = [
            "page by page",
            "step by step",
            "from start",
            "from beginning",
            "go through"
        ]
        use_sequential = any(k in query.lower() for k in SEQUENTIAL_KEYWORDS)
        search_results = await self._retrieve(rewritten_query, documents, use_sequential)
        reranked_results = search_results

        if not search_results:
            yield {"type": "text", "content": NO_SEARCHABLE_EXCERPTS}
            yield {"type": "done"}
            return

        # Step 4: Rerank results
        if not use_sequential:
            reranked_results = await self._rerank_results(
                rewritten_query,
                search_results,
                top_k=settings.RERANK_TOP_K
            )

        # Step 5: Confidence Threshold Block (Disabled to allow document answers)
        # We disabled the strict logger threshold because cross-encoder logits 
        # range arbitrarily (-10 to 10) causing artificial blocking.

        # Step 6: Build context from chunks
        context_chunks = []
        sources = []

        for result in reranked_results:
            context_chunks.append(f"[{result['doc_name']}, Page {result['page']}] {result['content']}")
            doc_obj = document_map.get(result["doc_id"])
            sources.append({
                "page": result["page"],
                "docId": result["doc_id"],
                "docName": result.get("doc_name", doc_obj.name if doc_obj else "Unknown")
            })

        context = "\n\n---\n\n".join(context_chunks)

        # Detect precise topic
        detected_topic = self.topic_service.detect_topic(query, [r["content"] for r in reranked_results])
        yield {"type": "topic", "topic": detected_topic}

        # Check for mode switch suggestion based on learning state
        weak_topics = []
        suggested_mode = None
        new_conf = None
        exam_state_prompt = ""
        suggest_text = ""
        
        session = _user_sessions.get(user_id, {"topics": [], "exam_history": []}) if user_id else None
        if session and detected_topic and detected_topic not in session["topics"]:
            session["topics"].append(detected_topic)
            if len(session["topics"]) > 5:
                session["topics"].pop(0)

        if db and user_id:
            suggested_mode = self.learning_state_service.get_suggested_mode(db, user_id, detected_topic)
            if suggested_mode:
                suggest_text = f"\n\nThe system recommends switching to [{suggested_mode}]. Integrate a smooth, natural-language invitation to switch to this mode at the end of your response."
                yield {"type": "suggest_mode", "suggest_mode": suggested_mode}
                
            if mode.upper() in ["REVISION", "EXAM"]:
                weak_topics = self.learning_state_service.get_weak_topics(db, user_id, limit=3)

        # Evaluate answer if taking a test/teacher mode in a prior turn
        if db and user_id and mode in ["TEACHER", "EXAM"] and conversation_history:
            last_msg = conversation_history[-1] if conversation_history else None
            eval_res = await self.evaluation_service.evaluate_answer(query, last_msg.get("content", ""), mode)
            new_conf = self.learning_state_service.update_confidence(db, user_id, detected_topic, eval_res["is_correct"])
            yield {"type": "confidence_score", "confidence_score": new_conf}
            
            if mode.upper() == "EXAM" and session is not None:
                session["exam_history"].append(eval_res["is_correct"])
                if len(session["exam_history"]) > 3:
                    session["exam_history"].pop(0)
                    
                history = session["exam_history"]
                if len(history) == 3 and all(history):
                    exam_state_prompt = "\nDifficulty: increase (user passed last 3 questions)"
                elif len(history) == 3 and not any(history):
                    exam_state_prompt = f"\nFocus Topic: {detected_topic}\nDifficulty: decrease (user failed last 3 questions)"
                else:
                    exam_state_prompt = "\nDifficulty: maintain"

        if user_id:
            _user_sessions[user_id] = session
            
        session_topics_text = f"\n\nSession Topics Studied:\n{', '.join(session['topics'])}" if session and session["topics"] else ""

        # Logging
        logger.info(f"[RAG Stream] Mode: {mode} | Retrieval: {'Sequential' if use_sequential else 'Vector'} | Pages: {len(sources)} | Topic: {detected_topic} | Conf: {new_conf} | Diff: {exam_state_prompt.strip()} | Suggest: {suggested_mode}")

        # Yield sources first so frontend can display them immediately
        yield {
            "type": "sources",
            "sources": sources
        }

        # Step 7: Generate response with LLM streaming
        system_prompt = NORMAL_DOCUMENT_PROMPT if mode.upper() == "NORMAL" else get_prompt_for_mode(mode)
        if use_sequential:
            system_prompt += "\nStay within the scope of the document. You may simplify or rephrase, but do not introduce unrelated concepts."
        if exam_state_prompt:
            system_prompt += f"\n\n## Exam State Memory{exam_state_prompt}"
        if suggest_text:
            system_prompt += suggest_text
        system_prompt += session_topics_text

        weak_topics_text = f"\n\nUser's Weak Topics:\n{', '.join(weak_topics)}\n(Use weak topics only if they are relevant to the current question.)" if weak_topics else ""

        user_prompt = f"""Context from documents:
{context}{weak_topics_text}

Question: {query}

Answer:"""

        messages = [{"role": "system", "content": system_prompt}]
        if conversation_history:
            for msg in conversation_history[-5:]:
                messages.append({"role": msg["role"], "content": msg["content"]})
        messages.append({"role": "user", "content": user_prompt})

        async for event in self._stream_completion(messages):
            yield event

    async def generate_without_context_stream(self, query: str, mode: str = "NORMAL", conversation_history: Optional[List[Dict[str, str]]] = None) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Generate a streaming response when no document context is available.
        """
        yield {
            "type": "sources",
            "sources": []
        }

        base_prompt = get_prompt_for_mode(mode)
        system_prompt = base_prompt + "\n\nIf the user asks an academic question, politely inform them that no documents are available and suggest they upload one to get started."

        messages = [{"role": "system", "content": system_prompt}]
        if conversation_history:
            for msg in conversation_history[-5:]:
                messages.append({"role": msg["role"], "content": msg["content"]})
        messages.append({"role": "user", "content": query})

        async for event in self._stream_completion(messages):
            yield event

    async def _stream_completion(self, messages: List[Dict[str, str]]) -> AsyncGenerator[Dict[str, Any], None]:
        finish_reason = None
        received_text = False
        try:
            stream = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=settings.CHAT_MAX_OUTPUT_TOKENS,
                temperature=0.7,
                stream=True,
            )
            async with stream:
                async for chunk in stream:
                    if getattr(chunk, "error", None):
                        finish_reason = "error"
                        break
                    if not chunk.choices:
                        continue
                    choice = chunk.choices[0]
                    content = choice.delta.content if choice.delta else None
                    if content:
                        received_text = True
                        yield {"type": "text", "content": content}
                    finish_reason = choice.finish_reason or finish_reason
                    if finish_reason == "error":
                        break
        except Exception as error:
            logger.warning("Tutor stream failed (%s)", type(error).__name__)
            finish_reason = "error"

        if finish_reason == "length":
            yield {"type": "notice", "reason": "length", "content": "This reply reached its length limit."}
        elif finish_reason != "stop" or not received_text:
            logger.warning("Tutor reply incomplete (finish reason: %s)", finish_reason)
            yield {"type": "notice", "reason": "interrupted", "content": "The AI reply was interrupted. Try sending the question again."}
        yield {"type": "done"}
