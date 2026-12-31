"""OpenAI-compatible HTTP client restricted to local servers."""

from __future__ import annotations

import base64
import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from pydantic import BaseModel, ConfigDict, ValidationError

from nfrenamer.llm.config import LLMSettings


class LocalBackendError(RuntimeError):
    """An actionable error from the local model server."""


class _NoRedirectHandler(HTTPRedirectHandler):
    """Prevent a localhost service from redirecting requests off-machine."""

    def redirect_request(
        self,
        request: Request,
        fp: Any,
        code: int,
        message: str,
        headers: Any,
        new_url: str,
    ) -> None:
        return None


class AIExtraction(BaseModel):
    """Validated fields returned by the local model."""

    model_config = ConfigDict(extra="ignore")

    tipo_documento: str
    emitente: str | None = None
    data: str | None = None
    hora: str | None = None
    valor_total: str | None = None
    de_onde_veio_a_data: str | None = None
    legivel: bool


class LMStudioBackend:
    """Client for LM Studio's local OpenAI-compatible API."""

    def __init__(self, settings: LLMSettings) -> None:
        self.settings = settings
        self.base_url = self._normalize_base_url(settings.lmstudio_url)

    @staticmethod
    def _normalize_base_url(value: str) -> str:
        parsed = urlsplit(value.strip())
        if (
            parsed.scheme != "http"
            or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise LocalBackendError("O LM Studio deve usar um endereço HTTP local (localhost).")
        if parsed.query or parsed.fragment:
            raise LocalBackendError(
                "O endereço do LM Studio não pode conter consulta ou fragmento."
            )
        path = parsed.path.rstrip("/")
        if not path.endswith("/v1"):
            path = f"{path}/v1" if path else "/v1"
        return f"http://{parsed.netloc}{path}"

    def list_models(self, timeout_s: float = 8) -> list[str]:
        """List model identifiers currently served by LM Studio."""
        request = Request(f"{self.base_url}/models", headers={"Accept": "application/json"})
        payload = self._request(request, timeout_s)
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            raise LocalBackendError(
                "O LM Studio retornou uma lista de modelos em formato inválido."
            )
        models = [item.get("id") for item in data if isinstance(item, dict)]
        return [model for model in models if isinstance(model, str) and model]

    def extract(self, image: bytes, model: str) -> AIExtraction:
        """Ask a vision model for conservative JSON, retrying invalid JSON once."""
        if not model.strip():
            raise LocalBackendError("Escolha um modelo de visão do LM Studio antes de usar a IA.")
        image_url = "data:image/png;base64," + base64.b64encode(image).decode("ascii")
        prompt = (
            "Analise a imagem de um documento brasileiro. Responda somente com um objeto JSON "
            "com as chaves tipo_documento, emitente, data (AAAA-MM-DD ou null), hora (HH:MM "
            "ou null), valor_total, de_onde_veio_a_data e legivel (boolean). Tipos permitidos: "
            "nfce_cupom, danfe, comanda, comprovante_cartao, ticket_estacionamento, "
            "recibo_manuscrito, orcamento_sem_valor_fiscal, correios, outro_nao_fiscal. "
            "Não invente valores: se a data ou a hora não estiver claramente visível, use null. "
            "Considere a data/hora da autorização ou do pagamento quando visível."
        )
        messages: list[dict[str, object]] = [
            {
                "role": "system",
                "content": "Você extrai dados sem inventar. Responda apenas JSON.",
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": image_url}},
                ],
            },
        ]
        body: dict[str, object] = {
            "model": model,
            "temperature": self.settings.temperature,
            "max_tokens": 500,
            "messages": messages,
        }
        for attempt in range(2):
            request = Request(
                f"{self.base_url}/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                method="POST",
            )
            timeout = (
                self.settings.first_call_timeout_s if attempt == 0 else self.settings.timeout_s
            )
            response = self._request(request, timeout)
            try:
                choices = response.get("choices")
                if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                    raise ValueError("A resposta do modelo não contém escolhas.")
                message = choices[0].get("message")
                if not isinstance(message, dict):
                    raise ValueError("A resposta do modelo não contém uma mensagem.")
                content = message.get("content")
                if not isinstance(content, str):
                    raise ValueError("A resposta do modelo não contém texto JSON.")
                json_text = self._json_object(content)
                return AIExtraction.model_validate_json(json_text)
            except (KeyError, IndexError, TypeError, ValueError, ValidationError) as exc:
                if attempt == 1:
                    raise LocalBackendError(
                        "O modelo não retornou o JSON esperado após duas tentativas."
                    ) from exc
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "A resposta anterior não era JSON válido. Retorne somente o "
                            "objeto JSON solicitado."
                        ),
                    }
                )
        raise LocalBackendError("Não foi possível interpretar a resposta do modelo.")

    @staticmethod
    def _json_object(content: str) -> str:
        cleaned = content.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.removeprefix("```").strip()
            if cleaned.casefold().startswith("json"):
                cleaned = cleaned[4:].strip()
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3].strip()
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < 0 or end < start:
            raise ValueError("A resposta não contém um objeto JSON.")
        return cleaned[start : end + 1]

    @staticmethod
    def _request(request: Request, timeout_s: float) -> dict[str, object]:
        try:
            opener = build_opener(ProxyHandler({}), _NoRedirectHandler())
            with opener.open(request, timeout=timeout_s) as response:
                decoded = response.read().decode("utf-8")
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise LocalBackendError(f"O servidor local retornou HTTP {exc.code}: {detail}") from exc
        except (TimeoutError, URLError, OSError) as exc:
            raise LocalBackendError(
                "LM Studio não respondeu. Inicie o servidor local do LM Studio e tente novamente."
            ) from exc
        try:
            payload = json.loads(decoded)
        except json.JSONDecodeError as exc:
            raise LocalBackendError(
                "O LM Studio retornou uma resposta que não é JSON válido."
            ) from exc
        if not isinstance(payload, dict):
            raise LocalBackendError("O LM Studio retornou uma resposta em formato inválido.")
        return payload
