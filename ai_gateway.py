
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from openai import AsyncOpenAI
from openai import APIStatusError, APITimeoutError

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(dotenv_path=BASE_DIR / ".env", override=True)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL") or "https://api.dellmar.xyz/v1"
OPENAI_MODEL = os.getenv("OPENAI_MODEL") or "kr/claude-haiku-4.5"

LOG_DIR = BASE_DIR / "ai_logs"
LOG_JSONL_FILE = LOG_DIR / "ai_logs.jsonl"

if not OPENAI_API_KEY:
    raise RuntimeError("Не найден OPENAI_API_KEY в .env")

openai_client = AsyncOpenAI(
    api_key=OPENAI_API_KEY,
    base_url=OPENAI_BASE_URL,
    timeout=90.0,
    max_retries=0,
)

FALLBACK_MODELS_RAW = [
    OPENAI_MODEL,
    "kr/claude-haiku-4.5",
    "gpt-5.4-mini",
    "kr/glm-5",
    "kr/claude-sonnet-4.6",
    "gpt-5.5",
]

FALLBACK_MODELS: list[str] = []
for model in FALLBACK_MODELS_RAW:
    if model and model not in FALLBACK_MODELS:
        FALLBACK_MODELS.append(model)


def safe_filename(text: str) -> str:
    text = text.replace("/", "_").replace("\\", "_").replace(":", "_")
    text = re.sub(r"[^a-zA-Z0-9а-яА-ЯёЁ_.-]+", "_", text)
    return text[:80]


def make_log_id(command_name: str, model: str | None = None) -> str:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    parts = [timestamp, safe_filename(command_name)]
    if model:
        parts.append(safe_filename(model))
    return "_".join(parts)


def append_jsonl(entry: dict[str, Any]) -> None:
    try:
        LOG_DIR.mkdir(exist_ok=True)
        with LOG_JSONL_FILE.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"Не удалось записать JSONL лог: {type(e).__name__}: {e}")


def write_text_log(filename: str, content: str) -> None:
    try:
        LOG_DIR.mkdir(exist_ok=True)
        (LOG_DIR / filename).write_text(content, encoding="utf-8")
    except Exception as e:
        print(f"Не удалось записать текстовый лог: {type(e).__name__}: {e}")


def response_to_log_text(response: Any) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, dict):
        return json.dumps(response, ensure_ascii=False, indent=2)
    if hasattr(response, "model_dump_json"):
        try:
            return response.model_dump_json(indent=2)
        except Exception:
            pass
    if hasattr(response, "model_dump"):
        try:
            return json.dumps(response.model_dump(), ensure_ascii=False, indent=2)
        except Exception:
            pass
    return repr(response)


def log_ai_request(log_id: str, model: str, command_name: str, command_text: str, messages: list[dict[str, str]]) -> None:
    entry = {
        "type": "ai_request",
        "time": datetime.now().isoformat(timespec="seconds"),
        "log_id": log_id,
        "model": model,
        "command": command_name,
        "command_text": command_text,
        "messages": messages,
    }
    append_jsonl(entry)
    write_text_log(
        f"{log_id}_request.txt",
        "AI REQUEST\n"
        f"TIME: {entry['time']}\n"
        f"MODEL: {model}\n"
        f"COMMAND: /{command_name}\n"
        f"COMMAND_TEXT: {command_text}\n\n"
        "MESSAGES SENT TO AI:\n"
        f"{json.dumps(messages, ensure_ascii=False, indent=2)}\n",
    )


def log_ai_response(log_id: str, model: str, raw_response: str, extracted_answer: str) -> None:
    entry = {
        "type": "ai_response",
        "time": datetime.now().isoformat(timespec="seconds"),
        "log_id": log_id,
        "model": model,
        "raw_response": raw_response,
        "extracted_answer": extracted_answer,
    }
    append_jsonl(entry)
    write_text_log(
        f"{log_id}_response.txt",
        "AI RESPONSE\n"
        f"TIME: {entry['time']}\n"
        f"MODEL: {model}\n\n"
        "RAW RESPONSE:\n"
        f"{raw_response}\n\n"
        "EXTRACTED ANSWER:\n"
        f"{extracted_answer}\n",
    )


def log_ai_error(log_id: str, model: str, error: Exception | str) -> None:
    error_text = str(error)
    entry = {
        "type": "ai_error",
        "time": datetime.now().isoformat(timespec="seconds"),
        "log_id": log_id,
        "model": model,
        "error": error_text,
    }
    append_jsonl(entry)
    write_text_log(
        f"{log_id}_error.txt",
        "AI ERROR\n"
        f"TIME: {entry['time']}\n"
        f"MODEL: {model}\n\n"
        f"{error_text}\n",
    )


def content_to_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        chunks = []
        for item in content:
            if isinstance(item, str):
                chunks.append(item)
            elif isinstance(item, dict):
                if "text" in item:
                    chunks.append(str(item["text"]))
                elif "content" in item:
                    chunks.append(str(item["content"]))
                elif "delta" in item:
                    chunks.append(str(item["delta"]))
            else:
                chunks.append(str(item))
        return "\n".join(chunks).strip()
    return str(content).strip()


def parse_sse_chat_chunks(text: str) -> str:
    chunks = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line.startswith("data:"):
            continue
        payload = line.removeprefix("data:").strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            continue
        for choice in data.get("choices", []):
            delta = choice.get("delta") or {}
            message = choice.get("message") or {}
            if isinstance(delta, dict) and delta.get("content"):
                chunks.append(str(delta["content"]))
            elif isinstance(message, dict) and message.get("content"):
                chunks.append(str(message["content"]))
            elif choice.get("text"):
                chunks.append(str(choice["text"]))
    return "".join(chunks).strip()


def extract_answer(response: Any) -> str:
    if isinstance(response, str):
        text = response.strip()
        sse_answer = parse_sse_chat_chunks(text)
        if sse_answer:
            return sse_answer
        try:
            return extract_answer(json.loads(text))
        except Exception:
            return text

    if isinstance(response, dict):
        if "error" in response:
            return f"API вернул ошибку: {response['error']}"
        choices = response.get("choices")
        if choices:
            choice = choices[0]
            if isinstance(choice, dict):
                delta = choice.get("delta")
                message = choice.get("message")
                if isinstance(delta, dict) and delta.get("content"):
                    return content_to_text(delta.get("content"))
                if isinstance(message, dict):
                    return content_to_text(message.get("content"))
                if isinstance(message, str):
                    return message.strip()
                if "text" in choice:
                    return content_to_text(choice.get("text"))
        if "output_text" in response:
            return content_to_text(response["output_text"])
        return str(response)

    if hasattr(response, "choices"):
        choices = getattr(response, "choices", None)
        if choices:
            choice = choices[0]
            message = getattr(choice, "message", None)
            if message is not None:
                if isinstance(message, str):
                    return message.strip()
                if isinstance(message, dict):
                    return content_to_text(message.get("content"))
                return content_to_text(getattr(message, "content", None))
            delta = getattr(choice, "delta", None)
            if delta is not None:
                if isinstance(delta, dict):
                    return content_to_text(delta.get("content"))
                return content_to_text(getattr(delta, "content", None))
            return content_to_text(getattr(choice, "text", None))

    if hasattr(response, "output_text"):
        return content_to_text(getattr(response, "output_text"))

    return str(response).strip()


async def call_ai(prompt: str, command_name: str = "unknown", command_text: str = "", max_tokens: int = 2500) -> str:
    last_error = "нет ошибки"
    for model in FALLBACK_MODELS:
        log_id = make_log_id(command_name, model)
        messages = [
            {
                "role": "system",
                "content": (
                    "Ты помощник Warden для настольной RPG Cairn 2e. "
                    "Ты работаешь с Campaign Packet и обязан возвращать обновлённый FULL STATE. "
                    "Строго соблюдай правила часов: /describe не двигает часы; часы двигаются только при адекватной фикшен-причине."
                ),
            },
            {"role": "user", "content": prompt},
        ]
        log_ai_request(log_id, model, command_name, command_text, messages)
        try:
            print(f"Пробую модель: {model}")
            response = await openai_client.chat.completions.create(
                model=model,
                messages=messages,
                max_tokens=max_tokens,
                stream=False,
            )
            raw_response = response_to_log_text(response)
            answer = extract_answer(response)
            log_ai_response(log_id, model, raw_response, answer)
            if answer and not answer.startswith("API вернул ошибку:"):
                print(f"Модель ответила: {model}")
                return answer
            last_error = f"{model}: {answer or 'пустой ответ'}"
            print(last_error)
        except APITimeoutError as e:
            last_error = f"{model}: timeout"
            print(last_error)
            log_ai_error(log_id, model, e)
            continue
        except APIStatusError as e:
            last_error = f"{model}: API error {e.status_code}: {e}"
            print(last_error)
            log_ai_error(log_id, model, e)
            if e.status_code in (429, 500, 502, 503, 504):
                continue
            return f"API вернул ошибку {e.status_code}: {e}"
        except Exception as e:
            last_error = f"{model}: {type(e).__name__}: {e}"
            print(last_error)
            log_ai_error(log_id, model, e)
            continue
    return f"Все модели сейчас недоступны. Последняя ошибка: {last_error}"


def get_ai_debug_info() -> dict[str, Any]:
    return {
        "OPENAI_BASE_URL": OPENAI_BASE_URL,
        "OPENAI_MODEL": OPENAI_MODEL,
        "FALLBACK_MODELS": FALLBACK_MODELS,
        "LOG_DIR": str(LOG_DIR),
        "LOG_JSONL_FILE": str(LOG_JSONL_FILE),
        "OPENAI_API_KEY_LOADED": bool(OPENAI_API_KEY),
    }
