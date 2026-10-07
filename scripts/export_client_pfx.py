import argparse
import getpass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs12


def main():
    parser = argparse.ArgumentParser(
        description="Password-protected client certificate for endpoint/browser import"
    )
    parser.add_argument("--cert", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--ca", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Output exists; refusing to replace a certificate")
    password = getpass.getpass("PFX password (minimum 12 characters): ")
    if len(password) < 12 or password != getpass.getpass("Confirm PFX password: "):
        raise SystemExit("Password too short or confirmation differs")
    args.output.write_bytes(
        pkcs12.serialize_key_and_certificates(
            b"Resurrect client",
            serialization.load_pem_private_key(args.key.read_bytes(), password=None),
            x509.load_pem_x509_certificate(args.cert.read_bytes()),
            [x509.load_pem_x509_certificate(args.ca.read_bytes())],
            serialization.BestAvailableEncryption(password.encode()),
        )
    )
    print("Protected client PFX exported. Import it only on its intended endpoint or browser.")


if __name__ == "__main__":
    main()
