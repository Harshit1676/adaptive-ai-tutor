"""
Document management endpoints
"""
import uuid
from datetime import datetime, timezone
from pathlib import Path
import logging
from typing import List
from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, BackgroundTasks
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.core.database import get_db
from app.core.config import settings
from app.core.auth import get_current_user
from app.models.user import User
from app.models.document import Document, DocumentStatus
from app.services.document_service import delete_document_vectors, process_uploaded_document

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])


class DocumentResponse(BaseModel):
    id: str
    name: str
    type: str
    size: str
    status: str
    pages: int
    dateAdded: str


class DocumentListResponse(BaseModel):
    documents: List[DocumentResponse]


@router.post("/upload")
def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Store the upload and schedule indexing after the response is sent."""
    if settings.EMBEDDING_PROVIDER == "openrouter" and not settings.OPENROUTER_API_KEY.strip():
        raise HTTPException(status_code=503, detail="OpenRouter embeddings are not configured")
    filename = file.filename or ""
    file_type = Path(filename).suffix.lower().lstrip(".")
    if file_type not in {"pdf", "docx", "txt"}:
        raise HTTPException(status_code=400, detail="Only PDF, DOCX, and TXT files are allowed")

    document_id = str(uuid.uuid4())
    path = Path(settings.UPLOAD_DIR) / f"{document_id}.{file_type}"
    max_bytes = settings.MAX_FILE_SIZE_MB * 1024 * 1024
    size = 0
    saved_file = False
    try:
        with path.open("xb") as destination:
            saved_file = True
            while block := file.file.read(1024 * 1024):
                size += len(block)
                if size > max_bytes:
                    raise HTTPException(status_code=413, detail=f"Files must be under {settings.MAX_FILE_SIZE_MB} MB")
                destination.write(block)
        if not size:
            raise HTTPException(status_code=400, detail="The file is empty")
        db.add(Document(
            id=document_id,
            user_id=current_user.id,
            name=filename,
            file_path=str(path),
            file_type=file_type,
            file_size=size,
            status=DocumentStatus.PENDING,
            embedding_provider=settings.EMBEDDING_PROVIDER,
        ))
        db.commit()
    except Exception:
        db.rollback()
        if saved_file:
            path.unlink(missing_ok=True)
        raise

    background_tasks.add_task(process_uploaded_document, document_id)
    return {"status": "processing", "docId": document_id}


@router.get("")
async def get_documents(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get all documents for the current user.
    """
    # Get all documents for the current user.
    documents = db.query(Document).filter(Document.user_id == current_user.id).order_by(Document.created_at.desc()).all()

    result = []
    for doc in documents:
        # Convert bytes to human readable
        size_bytes = doc.file_size or 0
        if size_bytes < 1024 * 1024:
            size_str = f"{size_bytes / 1024:.1f} KB"
        else:
            size_str = f"{size_bytes / (1024 * 1024):.1f} MB"

        # Calculate relative time
        created_at = doc.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        diff = datetime.now(timezone.utc) - created_at
        if diff.total_seconds() < 3600:
            time_str = f"{int(diff.total_seconds() / 60)} minutes ago"
        elif diff.total_seconds() < 86400:
            time_str = f"{int(diff.total_seconds() / 3600)} hours ago"
        else:
            time_str = f"{int(diff.total_seconds() / 86400)} days ago"

        result.append({
            "id": doc.id,
            "name": doc.name,
            "type": doc.file_type,
            "size": size_str,
            "status": doc.status.value,
            "pages": doc.page_count or 0,
            "dateAdded": time_str
        })

    return {"documents": result}


@router.delete("/{doc_id}")
def delete_document(
    doc_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Delete a document and its associated chunks.
    """
    document = db.query(Document).filter(Document.id == doc_id, Document.user_id == current_user.id).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    if document.status in {DocumentStatus.PENDING, DocumentStatus.PROCESSING}:
        raise HTTPException(status_code=409, detail="Wait for document processing to finish before deleting")

    path = Path(settings.UPLOAD_DIR) / Path(document.file_path).name
    delete_document_vectors(doc_id, document.embedding_provider)
    db.delete(document)
    db.commit()
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.exception("Could not remove the file for document %s", doc_id)

    logger.info(f"Document deleted: {doc_id}")
    return {"status": "deleted", "docId": doc_id}
