"""Minimal streaming client for a local Ollama server."""
from __future__ import annotations

import json
from typing import Any, Callable, Iterator

import requests


class OllamaError(RuntimeError):
    """User-facing failure talking to Ollama, with an actionable message."""


class OllamaClient:
    def __init__(self, base_url: str = "http://localhost:11434", timeout: int = 180) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    # -- health / discovery -------------------------------------------------
    def list_models(self) -> list[str]:
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=5)
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.RequestException as exc:
            raise OllamaError(self._unreachable_message(exc)) from exc
        except ValueError as exc:
            raise OllamaError(
                f"{self.base_url} responded, but not with Ollama's model list. "
                "Is another service using that port?"
            ) from exc
        names = [m.get("name", "") for m in data.get("models", [])]
        return sorted(n for n in names if n)

    def is_available(self) -> bool:
        try:
            self.list_models()
            return True
        except OllamaError:
            return False

    # -- generation ---------------------------------------------------------
    def chat_stream(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.1,
        should_cancel: Callable[[], bool] | None = None,
    ) -> Iterator[str]:
        """Yield answer fragments as they arrive from Ollama."""
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "options": {"temperature": float(temperature)},
        }
        try:
            response = requests.post(
                f"{self.base_url}/api/chat",
                json=payload,
                stream=True,
                timeout=self.timeout,
            )
        except requests.exceptions.RequestException as exc:
            raise OllamaError(self._unreachable_message(exc)) from exc

        with response:
            if response.status_code == 404:
                raise OllamaError(self._missing_model_message(model))
            if response.status_code >= 400:
                raise OllamaError(
                    f"Ollama returned HTTP {response.status_code}: "
                    f"{response.text[:400].strip() or 'no details'}"
                )
            try:
                for line in response.iter_lines(decode_unicode=True):
                    if should_cancel and should_cancel():
                        return
                    if not line:
                        continue
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue  # ignore keep-alive / partial frames
                    if event.get("error"):
                        raise OllamaError(str(event["error"]))
                    fragment = (event.get("message") or {}).get("content", "")
                    if fragment:
                        yield fragment
                    if event.get("done"):
                        return
            except requests.exceptions.RequestException as exc:
                raise OllamaError(
                    f"The connection to Ollama dropped while generating: {exc}"
                ) from exc

    # -- messages -----------------------------------------------------------
    def _unreachable_message(self, exc: Exception) -> str:
        return (
            f"Could not reach Ollama at {self.base_url}.\n\n"
            "• Install it from https://ollama.com\n"
            "• Start the server with:  ollama serve\n"
            "• Pull a model with:  ollama pull llama3.1\n\n"
            f"Details: {exc}"
        )

    def _missing_model_message(self, model: str) -> str:
        try:
            available = self.list_models()
        except OllamaError:
            available = []
        installed = ", ".join(available) if available else "none"
        return (
            f"Ollama does not have the model '{model}'.\n\n"
            f"Installed models: {installed}\n\n"
            f"Pull it with:  ollama pull {model}"
        )
