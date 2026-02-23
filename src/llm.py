"""LLM client — async httpx talking to an OpenAI-compatible API.

Copied from prototype1's llm_client.py with minor simplifications."""

import json
import logging

import httpx

logger = logging.getLogger(__name__)

SQL_TOOL = {
    "type": "function",
    "function": {
        "name": "execute_sql",
        "description": "Execute a SQL query against the DuckDB database.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The SQL query to execute (DuckDB SQL syntax)",
                }
            },
            "required": ["query"],
        },
    },
}


class LLMClient:
    def __init__(self, host: str, auth: str, *, timeout: float = 120.0):
        self._host = host
        self._auth = auth
        self._timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "LLMClient":
        self._client = httpx.AsyncClient(
            headers={"Authorization": self._auth},
            timeout=self._timeout,
        )
        return self

    async def __aexit__(self, *args):
        if self._client:
            await self._client.aclose()
            self._client = None

    async def complete(
        self,
        messages: list[dict],
        *,
        model: str,
        tools: list[dict] | None = None,
    ) -> dict:
        payload: dict = {"model": model, "messages": messages, "stream": False}
        if tools:
            payload["tools"] = tools

        url = f"{self._host}/chat/completions"
        resp = await self._client.post(url, json=payload)
        if resp.status_code != 200:
            raise RuntimeError(
                f"LLM provider error {resp.status_code}: {resp.text[:200]}"
            )
        return resp.json()

    async def complete_with_tools(
        self,
        messages: list[dict],
        *,
        model: str,
        tools: list[dict],
        tool_executor,
        max_iterations: int = 10,
    ) -> tuple[str, list[str], list[str]]:
        """Run the tool-calling loop. Returns (final_text, list_of_sql_queries, raw_responses)."""
        sql_log: list[str] = []
        raw_responses: list[str] = []

        for _ in range(max_iterations):
            result = await self.complete(messages, model=model, tools=tools)
            logger.debug("LLM result: %s", result)
            msg = result["choices"][0]["message"]
            content = msg.get("content") or ""
            raw_responses.append(content)
            tool_calls = msg.get("tool_calls")

            if not tool_calls:
                return content, sql_log, raw_responses

            messages.append(msg)
            for tc in tool_calls:
                func = tc.get("function", {})
                name = func.get("name", "")
                args = func.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}

                if name == "execute_sql":
                    sql_log.append(args.get("query", ""))

                tool_result = tool_executor(name, args)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.get("id", ""),
                        "content": tool_result,
                    }
                )

        return "Max tool iterations reached.", sql_log, raw_responses
