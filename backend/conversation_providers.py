"""Optional chat-completions transport for the conversational contract."""
import httpx
import re

from .ai import INPUT_BYTES, TIMEOUT, Response
from .store import encode


def token_count(data, key):
    value = data.get(key) if isinstance(data, dict) else None
    return value if type(value) is int and value >= 0 else None


def rate_limits(headers):
    limits = {}
    for name in ("retry-after", "x-ratelimit-limit-requests", "x-ratelimit-limit-tokens",
                 "x-ratelimit-remaining-requests", "x-ratelimit-remaining-tokens",
                 "x-ratelimit-reset-requests", "x-ratelimit-reset-tokens"):
        header = headers.get(name, "")
        if re.fullmatch(r"[0-9dhms.]{1,20}" if "-reset-" in name else r"[0-9]{1,12}", header):
            limits[name] = header
    return limits or None


def _groq_schema(node):
    """Strip array length keywords that trigger Groq strict json_validate_failed while keeping Python validation."""
    if isinstance(node, list):
        return [_groq_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    return {key: _groq_schema(value) for key, value in node.items() if key not in {"minItems", "maxItems"}}


class Groq:
    provider_name = "Groq"

    def __init__(self, key, model, *, alias, transport=None, secondary_key=""):
        self._key = key
        self._secondary_key = secondary_key if secondary_key and secondary_key != key else ""
        self.model = model
        self.initial_alias = alias
        self.transport = transport
        self.gpt_oss = model in ("openai/gpt-oss-20b", "openai/gpt-oss-120b")
        self.output_tokens = 1536 if self.gpt_oss else 768

    def secondary(self):
        return Groq(self._secondary_key, self.model, alias="secondary", transport=self.transport) if self._secondary_key else None

    def wire_payload(self, contract):
        config = contract["generationConfig"]
        return {"model": self.model,
                **({"reasoning_effort":"low","reasoning_format":"hidden"} if self.gpt_oss else {}),
                "messages": [
            {"role": "system", "content": contract["systemInstruction"]["parts"][0]["text"]},
            {"role": "user", "content": contract["contents"][0]["parts"][0]["text"]},
        ], "max_completion_tokens": self.output_tokens, "stream": False,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "harbourline_workspace", "strict": True, "schema": _groq_schema(config["responseJsonSchema"])}}}

    async def __call__(self, contract):
        payload = self.wire_payload(contract)
        if len(encode(payload).encode()) > INPUT_BYTES:
            return Response("input_limit")
        async with httpx.AsyncClient(timeout=TIMEOUT, trust_env=False, transport=self.transport) as client:
            reply = await client.post("https://api.groq.com/openai/v1/chat/completions",
                                      headers={"authorization": f"Bearer {self._key}"}, json=payload)
        category = f"{reply.status_code // 100}xx"
        limits = rate_limits(reply.headers)
        if not reply.is_success:
            try:
                data = reply.json()
            except ValueError:
                data = {}
            error = data.get("error") if isinstance(data,dict) else None
            allowed = {"json_validate_failed","invalid_request_error","rate_limit_exceeded","context_length_exceeded",
                       "invalid_api_key","model_not_found"}
            code = error.get("code") if isinstance(error,dict) else None
            detail = code if isinstance(code,str) and code in allowed else None
            return Response("provider_rate_limit" if reply.status_code == 429 else "provider_error",
                            http_class=category, http_status=reply.status_code,
                            failure_category=detail, provider_limits=limits,
                            credential_rejected=reply.status_code==401 and detail=="invalid_api_key")
        data = reply.json()
        if not isinstance(data, dict):
            return Response("provider_error", http_class=category, http_status=reply.status_code, provider_limits=limits)
        usage = data.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        combined = token_count(usage, "completion_tokens")
        reasoning = token_count(usage.get("completion_tokens_details"), "reasoning_tokens")
        output = None if self.gpt_oss else combined
        if reasoning is not None and combined is not None:
            if reasoning > combined:
                return Response("validation_failure", http_class=category, provider_limits=limits)
            output = combined - reasoning
        response = Response("blocked", input_tokens=token_count(usage, "prompt_tokens"), output_tokens=output,
                            thinking_tokens=reasoning, total_tokens=token_count(usage, "total_tokens"),
                            cached_tokens=token_count(usage.get("prompt_tokens_details"), "cached_tokens"),
                            http_class=category, http_status=reply.status_code, provider_limits=limits)
        choices = data.get("choices")
        if isinstance(choices, list) and len(choices) == 1 and isinstance(choices[0], dict):
            choice = choices[0]
            message = choice.get("message")
            reason = choice.get("finish_reason")
            if reason in ("stop", "length", "content_filter", "tool_calls"):
                response.finish_reason = reason
            if (choice.get("finish_reason") == "stop" and isinstance(message, dict)
                    and not message.get("refusal") and not message.get("tool_calls") and isinstance(message.get("content"), str)):
                response.status, response.text = "received", message["content"]
        return response
