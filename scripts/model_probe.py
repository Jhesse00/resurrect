"""Validate the configured provider's actual JSON-schema capability without recovery actions."""

import argparse
import asyncio
import json
import os

import httpx


async def probe(args):
    key = os.environ.get("RESURRECT_MODEL_API_KEY")
    if not key or not args.base_url.startswith("https://"):
        raise SystemExit("An HTTPS provider and local RESURRECT_MODEL_API_KEY are required")
    async with httpx.AsyncClient(timeout=60, trust_env=False, follow_redirects=False) as client:
        response = await client.post(
            args.base_url.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": args.model,
                "messages": [
                    {
                        "role": "user",
                        "content": 'Return only this JSON object: {"ready": true}. No recovery task is being executed.',
                    }
                ],
                "response_format": {"type": "json_object"} if args.response_format == "json_object" else {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "resurrect_handshake",
                        "strict": True,
                        "schema": {
                            "type": "object",
                            "properties": {"ready": {"type": "boolean", "enum": [True]}},
                            "required": ["ready"],
                            "additionalProperties": False,
                        },
                    },
                },
            },
        )
        response.raise_for_status()
        result = json.loads(response.json()["choices"][0]["message"]["content"])
        if result != {"ready": True}:
            raise SystemExit("Provider did not produce the required structured handshake")
        print(
            "Actual provider structured-output handshake passed. No machine action was requested."
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="https://api.openai.com/v1")
    parser.add_argument("--model", required=True)
    parser.add_argument("--response-format", choices=["json_schema", "json_object"], default="json_schema")
    asyncio.run(probe(parser.parse_args()))


if __name__ == "__main__":
    main()
