"""A minimal client for a local or hosted OpenAI-compatible chat endpoint."""

import json
import re
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SYSTEM_PROMPT = (
    "Write a single read-only DuckDB SELECT query that answers the question using only "
    "the supplied schema. Output only SQL and no explanation. Use the output columns "
    "requested in the question, in their specified order."
)


class ModelError(Exception):
    pass


@dataclass(frozen=True)
class Model:
    base_url: str
    name: str
    api_key: str = ""

    def generate(self, schema, question):
        payload = {
            "model": self.name,
            "temperature": 0,
            "max_tokens": 650,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Schema:\n{schema}\n\nQuestion:\n{question}"},
            ],
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = Request(
            self.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers=headers,
            method="POST",
        )
        try:
            with urlopen(request, timeout=120) as response:
                data = json.load(response)
            choice = data["choices"][0]
            content = choice["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("Empty response")
            return content.strip(), choice.get("finish_reason")
        except HTTPError as exc:
            raise ModelError(f"Model endpoint returned HTTP {exc.code}.") from exc
        except (URLError, TimeoutError, TypeError, ValueError, KeyError, IndexError) as exc:
            raise ModelError("Could not read a model response.") from exc


def extract_sql(model_text):
    match = re.fullmatch(r"```(?:sql)?\s*(.+?)\s*```", model_text, re.IGNORECASE | re.DOTALL)
    return (match.group(1) if match else model_text).strip()
