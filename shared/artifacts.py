import asyncio
import base64
import hashlib
import re
from pathlib import Path

CHUNK = 49152
MAX_SIZE = 16 * 1024 * 1024


class ArtifactStore:
    def __init__(self, root: Path):
        self.root = root

    def path(self, device: str, session: str, digest: str):
        from uuid import UUID

        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Invalid artifact digest")
        return self.root / str(UUID(device)) / str(UUID(session)) / digest

    def put(self, device: str, session: str, digest: str, index: int, content: str):
        if not 0 <= index < (MAX_SIZE // CHUNK + 1):
            raise ValueError("Artifact exceeds size bound")
        data = base64.b64decode(content, validate=True)
        if len(data) > CHUNK:
            raise ValueError("Chunk too large")
        directory = self.path(device, session, digest).with_suffix(".parts")
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / str(index)
        if path.exists() and path.read_bytes() != data:
            raise ValueError("Artifact chunk already contains different bytes")
        path.write_bytes(data)

    def commit(self, device: str, session: str, digest: str, chunks: int):
        target = self.path(device, session, digest)
        if target.exists():
            return
        if not 1 <= chunks <= (MAX_SIZE // CHUNK + 1):
            raise ValueError("Invalid chunk count")
        directory = target.with_suffix(".parts")
        temporary = target.with_suffix(".assembling")
        size = 0
        with temporary.open("wb") as destination:
            for index in range(chunks):
                data = (directory / str(index)).read_bytes()
                size += len(data)
                if size > MAX_SIZE:
                    raise ValueError("Artifact exceeds size bound")
                destination.write(data)
        with temporary.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != digest:
                raise ValueError("Artifact hash mismatch")
        temporary.replace(target)

    def get(self, device: str, session: str, digest: str, index: int):
        target = self.path(device, session, digest)
        size = target.stat().st_size
        chunks = max(1, (size + CHUNK - 1) // CHUNK)
        if not 0 <= index < chunks:
            raise ValueError("Chunk index out of bounds")
        with target.open("rb") as source:
            source.seek(index * CHUNK)
            data = source.read(CHUNK)
        return {"chunks": chunks, "content": base64.b64encode(data).decode()}


async def upload(client, device: str, session: str, path: Path):
    if path.stat().st_size > MAX_SIZE:
        raise ValueError("Tool log exceeds artifact size bound; review locally")
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
        source.seek(0)
        index = 0
        while True:
            content = source.read(CHUNK)
            if not content and index:
                break
            await client.request(
                "POST",
                f"/v1/agent/{device}/{session}/artifacts/{digest}/{index}",
                {"content": base64.b64encode(content).decode()},
            )
            await asyncio.sleep(0.75)  # Remain below the authenticated peer rate limit.
            index += 1
            if not content:
                break
    await client.request(
        "POST", f"/v1/agent/{device}/{session}/artifacts/{digest}/commit", {"chunks": index}
    )


async def download(client, store: ArtifactStore, device: str, session: str, digest: str):
    target = store.path(device, session, digest)
    if target.is_file():
        with target.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() == digest:
                return
        raise ValueError("Stored artifact hash mismatch; inspect local evidence storage")
    index, chunks = 0, 1
    while index < chunks:
        value = await client.request("GET", f"/v1/artifacts/{device}/{session}/{digest}/{index}")
        chunks = value["chunks"]
        store.put(device, session, digest, index, value["content"])
        index += 1
        if index < chunks:
            await asyncio.sleep(0.75)
    store.commit(device, session, digest, chunks)
