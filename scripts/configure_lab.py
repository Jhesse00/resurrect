"""Create local secrets and PKI. Print paths only, never secret values."""

import argparse
import datetime as dt
import getpass
import ipaddress
import json
import os
import secrets
from pathlib import Path
from uuid import uuid4

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from bridge.hypervisor.virtualbox import default_executable
from controller.api.session import password_hash
from shared.security import grant_public_key


def write_json(path: Path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def pki(directory: Path, mac_host: str, windows_host: str):
    directory.mkdir()
    now = dt.datetime.now(dt.UTC)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Resurrect private lab CA")])
    ca = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
        .add_extension(
            x509.KeyUsage(False, False, False, False, False, True, True, False, False),
            True,
        )
        .sign(ca_key, hashes.SHA256())
    )
    (directory / "ca.pem").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (directory / "ca.key").write_bytes(
        ca_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    for label, host, client in [
        ("controller", mac_host, False),
        ("bridge", windows_host, False),
        ("controller-client", mac_host, True),
        ("recovery-client", windows_host, True),
        ("endpoint-client", mac_host, True),
        ("dashboard-client", mac_host, True),
    ]:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, label)])
        names = []
        for candidate in {host, "localhost", "127.0.0.1"}:
            try:
                names.append(x509.IPAddress(ipaddress.ip_address(candidate)))
            except ValueError:
                names.append(x509.DNSName(candidate))
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(days=90))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .add_extension(x509.SubjectAlternativeName(names), False)
            .add_extension(
                x509.ExtendedKeyUsage(
                    [ExtendedKeyUsageOID.CLIENT_AUTH if client else ExtendedKeyUsageOID.SERVER_AUTH]
                ),
                False,
            )
            .sign(ca_key, hashes.SHA256())
        )
        (directory / f"{label}.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        (directory / f"{label}.key").write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
    if os.name != "nt":
        for path in directory.glob("*.key"):
            path.chmod(0o600)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mac-host", required=True)
    parser.add_argument("--windows-host", required=True)
    parser.add_argument("--network", required=True, help="Lab CIDR, e.g. 192.168.1.0/24")
    parser.add_argument("--output", type=Path, default=Path("var/lab"))
    parser.add_argument("--model-base-url", default="https://api.openai.com/v1")
    parser.add_argument("--model-name", required=True)
    parser.add_argument("--model-response-format", choices=["json_schema", "json_object"], default="json_schema")
    parser.add_argument("--admin-password-file", type=Path, help="Protected local file; omit to prompt interactively")
    args = parser.parse_args()
    ipaddress.ip_network(args.network)
    if args.output.exists():
        raise SystemExit("Output already exists; never silently replace enrolled secrets")
    password = (
        args.admin_password_file.read_text(encoding="utf-8-sig").strip()
        if args.admin_password_file else getpass.getpass("Initial administrator password (minimum 12 characters): ")
    )
    if len(password) < 12 or (not args.admin_password_file and password != getpass.getpass("Confirm password: ")):
        raise SystemExit("Password too short or confirmation differs")
    root = args.output.resolve()
    root.mkdir(parents=True)
    pki(root / "pki", args.mac_host, args.windows_host)
    device_id = str(uuid4())
    bridge_secret, endpoint_secret, recovery_secret, grant_secret = [
        secrets.token_hex(32) for _ in range(4)
    ]
    networks = [args.network, "127.0.0.0/8", "::1/128"]
    write_json(
        root / "controller.json",
        {
            "data_dir": "var/controller",
            "bridge_url": f"https://{args.windows_host}:9443",
            "bridge_key_id": "controller",
            "bridge_secret": bridge_secret,
            "grant_secret": grant_secret,
            "session_secret": secrets.token_hex(32),
            "ca_file": "var/lab/pki/ca.pem",
            "client_cert": "var/lab/pki/controller-client.pem",
            "client_key": "var/lab/pki/controller-client.key",
            "keys": {
                "endpoint-demo": {
                    "secret": endpoint_secret,
                    "role": "endpoint",
                    "device_id": device_id,
                }
            },
            "users": {
                "admin": {
                    "password_hash": password_hash(password),
                    "role": "administrator",
                }
            },
            "networks": networks,
            "origin": f"https://{args.mac_host}:8443",
            "dashboard_dir": "dashboard/dist",
            "model_base_url": args.model_base_url,
            "model_name": args.model_name,
            "model_response_format": args.model_response_format,
            "qualification_mode": True,
        },
    )
    write_json(
        root / "bridge.json",
        {
            "data_dir": str(root / "bridge-state"),
            "vboxmanage": default_executable().as_posix(),
            "grant_public_key": grant_public_key(grant_secret),
            "networks": networks,
            "qualification_mode": True,
            "keys": {
                "controller": {"secret": bridge_secret, "role": "controller"},
                "recovery-demo": {
                    "secret": recovery_secret,
                    "role": "recovery",
                    "device_id": device_id,
                },
            },
            "devices": [],
        },
    )
    write_json(
        root / "endpoint.json",
        {
            "controller_url": f"https://{args.mac_host}:8443",
            "device_id": device_id,
            "key_id": "endpoint-demo",
            "secret": endpoint_secret,
            "required_services": ["EventLog", "RpcSs", "Schedule"],
            "probe_directory": "C:/ProgramData/Resurrect/Endpoint",
            "client_certificate_thumbprint": None,
        },
    )
    write_json(
        root / "recovery.json",
        {
            "bridge_url": "https://10.0.2.2:9443",
            "device_id": device_id,
            "key_id": "recovery-demo",
            "secret": recovery_secret,
            "grant_public_key": grant_public_key(grant_secret),
            "ca_file": "X:/Resurrect/ca.pem",
            "log_dir": "X:/Resurrect/logs",
            "repair_wim": "OPTICAL:/ResurrectSources/repair.wim",
            "repair_wim_index": 1,
            "repair_wim_sha256": "",
            "client_cert": None,
            "client_key": None,
        },
    )
    # VirtualBox NAT exposes its host at 10.0.2.2; add this SAN to bridge certificate.
    certificate = root / "pki/bridge.pem"
    ca_key = serialization.load_pem_private_key((root / "pki/ca.key").read_bytes(), password=None)
    ca = x509.load_pem_x509_certificate((root / "pki/ca.pem").read_bytes())
    old = x509.load_pem_x509_certificate(certificate.read_bytes())
    san = list(old.extensions.get_extension_for_class(x509.SubjectAlternativeName).value)
    san.append(x509.IPAddress(ipaddress.ip_address("10.0.2.2")))
    now = dt.datetime.now(dt.UTC)
    renewed = (
        x509.CertificateBuilder()
        .subject_name(old.subject)
        .issuer_name(ca.subject)
        .public_key(old.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=90))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .add_extension(x509.SubjectAlternativeName(san), False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
        .sign(ca_key, hashes.SHA256())
    )
    certificate.write_bytes(renewed.public_bytes(serialization.Encoding.PEM))
    # NAT connections arrive from localhost on the Windows host. Controller allows lab LAN.
    print(
        f"Created configuration and private PKI in {root}. Protect this directory; see docs/setup.md."
    )


if __name__ == "__main__":
    main()
