"""Select the chat completion provider and model for the backend."""

from functools import lru_cache
from groq import AsyncGroq
from openai import AsyncOpenAI

from app.core.config import settings


@lru_cache(maxsize=1)
def create_llm_client() -> tuple[AsyncOpenAI | AsyncGroq, str]:
    openrouter_key = settings.OPENROUTER_API_KEY.strip()
    if openrouter_key:
        client = AsyncOpenAI(
            api_key=openrouter_key,
            base_url="https://openrouter.ai/api/v1",
            timeout=60.0,
        )
        return client, settings.OPENROUTER_MODEL

    return AsyncGroq(api_key=settings.GROQ_API_KEY), settings.GROQ_MODEL


async def close_llm_client() -> None:
    if create_llm_client.cache_info().currsize:
        client, _ = create_llm_client()
        await client.close()
        create_llm_client.cache_clear()
