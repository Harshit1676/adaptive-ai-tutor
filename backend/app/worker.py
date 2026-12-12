from celery import Celery
from app.core.config import settings
from app.services.document_service import DocumentService

# Initialize Celery app
celery_app = Celery(
    "rag_assistant_tasks",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True
)

@celery_app.task(name="process_document_task")
def process_document_task(document_id: str):
    DocumentService().process_document(document_id)
