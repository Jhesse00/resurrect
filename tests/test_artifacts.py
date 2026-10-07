import base64
import hashlib
from uuid import uuid4

import pytest

from shared.artifacts import ArtifactStore, download


def test_complete_artifact_verified_and_immutable(tmp_path):
    store = ArtifactStore(tmp_path)
    device, session = str(uuid4()), str(uuid4())
    data = b"real command output\n" * 100
    digest = hashlib.sha256(data).hexdigest()
    store.put(device, session, digest, 0, base64.b64encode(data).decode())
    store.commit(device, session, digest, 1)
    assert base64.b64decode(store.get(device, session, digest, 0)["content"]) == data
    with pytest.raises(ValueError):
        store.put(device, session, digest, 0, base64.b64encode(b"different").decode())


def test_wrong_hash_never_published(tmp_path):
    store = ArtifactStore(tmp_path)
    device, session = str(uuid4()), str(uuid4())
    store.put(device, session, "a" * 64, 0, base64.b64encode(b"wrong").decode())
    with pytest.raises(ValueError):
        store.commit(device, session, "a" * 64, 1)
    assert not store.path(device, session, "a" * 64).exists()


def test_artifact_path_cannot_escape(tmp_path):
    with pytest.raises(ValueError):
        ArtifactStore(tmp_path).path(str(uuid4()), str(uuid4()), "../../secrets")


async def test_completed_download_is_verified_and_reused(tmp_path):
    store = ArtifactStore(tmp_path)
    device, session = str(uuid4()), str(uuid4())
    content = b"recorded repair output"
    digest = hashlib.sha256(content).hexdigest()
    store.put(device, session, digest, 0, base64.b64encode(content).decode())
    store.commit(device, session, digest, 1)

    class NoRequests:
        async def request(self, *args):
            raise AssertionError("Completed evidence must not be repeatedly transferred")

    await download(NoRequests(), store, device, session, digest)
    store.path(device, session, digest).write_bytes(b"tampered")
    with pytest.raises(ValueError, match="Stored artifact hash mismatch"):
        await download(NoRequests(), store, device, session, digest)
