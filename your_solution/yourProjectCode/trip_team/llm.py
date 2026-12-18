"""LLM wiring: model factory and the single structured-output entry point."""
import json
import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from pydantic import BaseModel, ValidationError

DEFAULT_MODEL = "anthropic:claude-sonnet-5-5"


class AgentOutputError(Exception):
    """LLM output still invalid after one retry."""


class MissingApiKeyError(RuntimeError):
    """ANTHROPIC_API_KEY is not configured."""


def get_llm():
    if not os.getenv("TRIP_NO_DOTENV"):
        load_dotenv()
    model = os.getenv("TRIP_LLM") or DEFAULT_MODEL
    if model.startswith("anthropic:") and not os.getenv("ANTHROPIC_API_KEY"):
        raise MissingApiKeyError(
            "ANTHROPIC_API_KEY is missing. Set ANTHROPIC_API_KEY in .env (see README) "
            "or set it in the environment."
        )
    # Sonnet 5.5 / Haiku 5 / Fable / Mythos reject non-default temperature: omit it there, use 0 elsewhere.
    if any(tag in model for tag in ("claude-sonnet-5-5", "claude-fable-5", "claude-mythos-5", "claude-haiku-5")):
        return init_chat_model(model)
    return init_chat_model(model, temperature=0)


def structured(schema: type[BaseModel], system: str, user: str, *, llm=None,
               cache_dir: Optional[Path] = None) -> BaseModel:
    """One structured call; on invalid output retry once with the error appended to `user`."""
    llm = llm if llm is not None else get_llm()
    runnable = llm.with_structured_output(schema)
    prompt = user
    last: Exception | None = None
    for attempt in range(2):
        try:
            result = runnable.invoke([("system", system), ("user", prompt)])
            if isinstance(result, dict):
                result = schema.model_validate(result)
            if not isinstance(result, schema):
                raise ValueError(f"unexpected output type {type(result).__name__}")
            if cache_dir is not None:
                cache_dir = Path(cache_dir)
                cache_dir.mkdir(parents=True, exist_ok=True)
                (cache_dir / "prompt.txt").write_text(f"# SYSTEM\n{system}\n\n# USER\n{prompt}\n", encoding="utf-8")
                (cache_dir / "output.json").write_text(
                    json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
            return result
        except (ValidationError, ValueError) as e:
            last = e
            prompt = f"{user}\n\nYour previous output was invalid:\n{e}\nReturn corrected output."
    raise AgentOutputError(f"LLM output invalid after retry: {last}")
