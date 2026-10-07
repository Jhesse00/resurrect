import json
import ssl

import httpx

from shared.security import signed_headers


class SignedClient:
    def __init__(
        self,
        url: str,
        key_id: str,
        secret: str,
        ca: str,
        client_cert: str | None = None,
        client_key: str | None = None,
    ):
        if not url.startswith("https://") or len(secret) < 32:
            raise ValueError("Verified HTTPS and a strong credential are mandatory")
        context = ssl.create_default_context(cafile=ca)
        if client_cert:
            context.load_cert_chain(client_cert, client_key)
        self.client = httpx.AsyncClient(
            base_url=url.rstrip("/"),
            verify=context,
            timeout=30,
            follow_redirects=False,
            trust_env=False,
        )
        self.key_id, self.secret = key_id, secret

    async def request(self, method: str, target: str, value=None):
        body = b"" if value is None else json.dumps(value, separators=(",", ":")).encode()
        response = await self.client.request(
            method,
            target,
            content=body,
            headers=signed_headers(self.key_id, self.secret, method, target, body),
        )
        response.raise_for_status()
        return response.json()

    async def close(self):
        await self.client.aclose()
