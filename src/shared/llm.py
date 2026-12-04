from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from shared.config import settings


def get_llm() -> BaseChatModel:
    return init_chat_model(
        model_provider=settings.LLM_PROVIDER,
        model=settings.LLM_MODEL,
        api_key=settings.GOOGLE_API_KEY,
)