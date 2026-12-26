"""Live local-only inference check. Run python -m scripts.check_ollama."""
import sys

from pydantic import BaseModel

from backend.ai.base_provider import Message
from backend.ai.exceptions import LLMError
from backend.ai.llm_service import LLMService
from backend.ai.prompts import SYSTEM_PROMPT


class Definition(BaseModel):
    term: str
    meaning: str


def main() -> int:
    service = LLMService.local()
    provider = service.provider
    print("Ollama", provider.check_connection(), "| installed:", provider.list_models(), flush=True)
    print("Selected:", service.settings.ollama_model, flush=True)
    for prompt in ("What is machine learning?", "AI aur machine learning mein kya difference hai?",
                   "Explain RAG in simple language.", "What is an SDE internship?",
                   "Mujhe interview preparation mein help karo.", "इंटर्नशिप क्या है?",
                   "Aaj maine Google mein apply kiya hai"):
        response = provider.generate_response(prompt, SYSTEM_PROMPT + " Use at most two short sentences.")
        print(f"\n{prompt}\n{response.text}\n{response.seconds:.2f}s | tokens {response.input_tokens}/{response.output_tokens}", flush=True)
    definition = provider.generate_structured_response("Define internship briefly using the fields term and meaning.", Definition)
    print("Validated JSON:", definition.model_dump_json(), flush=True)
    print("Stream:", "".join(provider.stream_response([Message("user", "Say hello in one short sentence.")])), flush=True)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (LLMError, KeyboardInterrupt) as exc:
        sys.exit(f"Live check stopped: {exc}")
