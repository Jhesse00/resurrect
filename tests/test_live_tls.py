"""Real loopback mTLS/HMAC and read-only VBox integration; no guest recovery assertion."""

import asyncio
import socket
import ssl
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn

from bridge.config import BridgeSettings
from bridge.main import create_app as bridge_app
from scripts.configure_lab import pki
from shared.client import SignedClient
from shared.security import grant_public_key


def listener():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    return sock


@pytest.mark.integration
def test_real_mtls_hmac_network_and_virtualbox_allowlist(tmp_path):
    executable = Path("C:/Program Files/Oracle/VirtualBox/VBoxManage.exe")
    if not executable.exists():
        pytest.skip("Real VirtualBox read-only integration requires the Windows host")
    certificates = tmp_path / "pki"
    pki(certificates, "127.0.0.1", "127.0.0.1")
    ca = str(certificates / "ca.pem")
    sock = listener()
    port = sock.getsockname()[1]
    config = BridgeSettings(
        data_dir=tmp_path / "bridge",
        vboxmanage=executable,
        grant_public_key=grant_public_key("g" * 32),
        keys={"controller": {"secret": "c" * 32, "role": "controller"}},
        networks=["127.0.0.0/8"],
        devices=[],
    )
    server = uvicorn.Server(
        uvicorn.Config(
            bridge_app(config),
            host="127.0.0.1",
            port=port,
            ssl_certfile=str(certificates / "bridge.pem"),
            ssl_keyfile=str(certificates / "bridge.key"),
            ssl_ca_certs=ca,
            ssl_cert_reqs=ssl.CERT_REQUIRED,
            log_level="error",
            proxy_headers=False,
        )
    )
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    try:
        deadline = time.time() + 10
        while not server.started and time.time() < deadline:
            time.sleep(0.05)
        assert server.started

        async def inspect():
            client = SignedClient(
                f"https://127.0.0.1:{port}",
                "controller",
                "c" * 32,
                ca,
                str(certificates / "controller-client.pem"),
                str(certificates / "controller-client.key"),
            )
            try:
                result = await client.request("GET", "/v1/discovery")
                # Actual VBoxManage runs, but the four existing VMs remain outside the allowlist.
                assert result == {"vms": [], "profiles": []}
            finally:
                await client.close()

        asyncio.run(inspect())
        with httpx.Client(verify=ssl.create_default_context(cafile=ca), trust_env=False) as client:
            with pytest.raises(httpx.TransportError):
                client.get(f"https://127.0.0.1:{port}/v1/discovery")
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
    assert not thread.is_alive()
