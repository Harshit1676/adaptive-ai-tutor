"""
Document processing service
Handles PDF/DOCX parsing, chunking, and vector embedding generation
"""
import os
import uuid
import logging
from threading import Lock
from typing import List, Dict, Any
from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue, PointStruct

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.document import Document, DocumentChunk, DocumentStatus
from app.services.embedding_service import get_embedding_service
from app.services.vector_store import collection_for_provider, ensure_collection, vector_store

logger = logging.getLogger(__name__)
_pdf_lock = Lock()


class DocumentService:
    """
    Service for document parsing, chunking, and embedding.
    """

    def __init__(self):
        self.upload_dir = settings.UPLOAD_DIR
        os.makedirs(self.upload_dir, exist_ok=True)

    def _parse_pdf(self, file_path: str) -> List[Dict[str, Any]]:
        """
        Parse PDF file and extract text by page.
        Uses PyMuPDF for structure-aware parsing.
        """
        try:
            import fitz  # PyMuPDF

            doc = fitz.open(file_path)
            pages = []

            for page_num in range(len(doc)):
                page = doc[page_num]
                text = page.get_text()

                # Try to preserve table structure
                tables = page.find_tables()
                if tables:
                    # Extract tables separately for better structure
                    for table in tables:
                        table_text = table.extract()
                        # Format table as markdown-like structure
                        formatted_table = "\n".join(
                            " | ".join(str(cell) if cell else "" for cell in row)
                            for row in table_text
                        )
                        text += f"\n\n[Table]\n{formatted_table}\n[/Table]\n"

                pages.append({
                    "page_number": page_num + 1,
                    "content": text.strip()
                })

            doc.close()
            return pages

        except ImportError:
            raise RuntimeError("PyMuPDF not installed. Install with: pip install PyMuPDF")
        except Exception as e:
            raise RuntimeError(f"Error parsing PDF: {e}")

    def _parse_docx(self, file_path: str) -> List[Dict[str, Any]]:
        """
        Parse DOCX file and extract text.
        """
        try:
            from docx import Document

            doc = Document(file_path)
            pages = []
            current_content = []
            page_num = 1

            for para in doc.paragraphs:
                if para.text.strip():
                    current_content.append(para.text)

                # Simple page break detection (approximate)
                if len(current_content) > 5000:  # Rough page boundary
                    pages.append({
                        "page_number": page_num,
                        "content": "\n".join(current_content).strip()
                    })
                    current_content = []
                    page_num += 1

            if current_content:
                pages.append({
                    "page_number": page_num,
                    "content": "\n".join(current_content).strip()
                })

            return pages

        except ImportError:
            raise RuntimeError("python-docx not installed. Install with: pip install python-docx")
        except Exception as e:
            raise RuntimeError(f"Error parsing DOCX: {e}")

    def _parse_txt(self, file_path: str) -> List[Dict[str, Any]]:
        """
        Parse plain text file.
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()

            # Split into approximate pages (3000 chars per page)
            pages = []
            page_size = 3000
            page_num = 1

            for i in range(0, len(content), page_size):
                chunk = content[i:i + page_size]
                pages.append({
                    "page_number": page_num,
                    "content": chunk.strip()
                })
                page_num += 1

            return pages

        except Exception as e:
            raise RuntimeError(f"Error parsing TXT: {e}")

    def _chunk_content(
        self,
        content: str,
        chunk_size: int = 512,
        overlap: int = 50
    ) -> List[str]:
        """
        Split content into overlapping chunks for better retrieval.
        Preserves sentence boundaries where possible.
        """
        chunks = []
        start = 0

        while start < len(content):
            end = start + chunk_size

            # Try to end at sentence boundary
            if end < len(content):
                # Look for sentence end within 50 chars of chunk end
                search_range = content[end - 50:end + 50] if end > 50 else content[:end + 50]
                for punct in ['.', '!', '?', '\n']:
                    last_idx = search_range.rfind(punct)
                    if last_idx != -1:
                        if end > 50:
                            end = (end - 50) + last_idx + 1
                        else:
                            end = last_idx + 1
                        break

            chunk = content[start:end].strip()
            if chunk:
                chunks.append(chunk)

            if end >= len(content):
                break
            start = max(start + 1, end - overlap)

        return chunks

    def process_document(self, document_id: str) -> None:
        """Parse, embed and index one uploaded document in a background thread."""
        with SessionLocal() as db:
            claimed = db.query(Document).filter(
                Document.id == document_id, Document.status == DocumentStatus.PENDING
            ).update({Document.status: DocumentStatus.PROCESSING})
            db.commit()
            if not claimed:
                return

            document = db.get(Document, document_id)
            provider = document.embedding_provider
            collection = collection_for_provider(provider)
            wrote_vectors = False
            try:
                parser = {"pdf": self._parse_pdf, "docx": self._parse_docx, "txt": self._parse_txt}
                if document.file_type == "pdf":
                    with _pdf_lock:
                        pages = self._parse_pdf(document.file_path)
                else:
                    pages = parser[document.file_type](document.file_path)
                chunks = [
                    (page["page_number"], chunk)
                    for page in pages
                    for chunk in self._chunk_content(
                        page["content"], chunk_size=settings.CHUNK_SIZE, overlap=settings.CHUNK_OVERLAP
                    )
                ]
                if not chunks:
                    raise ValueError("This file contains no extractable text.")

                embedder = get_embedding_service()
                batch_size = 64
                for offset in range(0, len(chunks), batch_size):
                    batch = chunks[offset:offset + batch_size]
                    embeddings = embedder.generate_embeddings_batch([content for _, content in batch], provider)
                    points = []
                    for index, ((page, content), embedding) in enumerate(zip(batch, embeddings, strict=True)):
                        chunk_id = str(uuid.uuid4())
                        db.add(DocumentChunk(
                            id=chunk_id,
                            document_id=document_id,
                            content=content,
                            page_number=page,
                            chunk_index=offset + index,
                            token_count=len(content) // 4,
                            embedding_id=chunk_id,
                        ))
                        points.append(PointStruct(id=chunk_id, vector=embedding, payload={
                            "content": content,
                            "document_id": document_id,
                            "document_name": document.name,
                            "page_number": page,
                        }))
                    with vector_store() as client:
                        if offset == 0:
                            ensure_collection(client, collection, len(embeddings[0]))
                        wrote_vectors = True
                        client.upsert(collection, points=points, wait=True)

                document.page_count = len(pages)
                document.status = DocumentStatus.READY
                db.commit()
            except Exception:
                db.rollback()
                if wrote_vectors:
                    try:
                        delete_document_vectors(document_id, provider)
                    except Exception:
                        logger.exception("Could not clean up vectors for document %s", document_id)
                document.status = DocumentStatus.FAILED
                db.commit()
                raise


def delete_document_vectors(document_id: str, provider: str) -> None:
    with vector_store() as client:
        collection = collection_for_provider(provider)
        if client.collection_exists(collection):
            client.delete(
                collection,
                points_selector=FilterSelector(filter=Filter(must=[
                    FieldCondition(key="document_id", match=MatchValue(value=document_id))
                ])),
                wait=True,
            )


def process_uploaded_document(document_id: str) -> None:
    try:
        DocumentService().process_document(document_id)
    except Exception:
        logger.exception("Could not index document %s", document_id)
