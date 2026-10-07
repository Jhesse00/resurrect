import argparse
import ssl

import uvicorn


def main():
    parser = argparse.ArgumentParser(
        description="Run Resurrect with verified TLS; no insecure serving mode"
    )
    parser.add_argument("component", choices=["controller", "bridge"])
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--client-ca")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8443)
    args = parser.parse_args()
    uvicorn.run(
        f"{args.component}.main:app_factory",
        factory=True,
        host=args.host,
        port=args.port,
        ssl_certfile=args.cert,
        ssl_keyfile=args.key,
        ssl_ca_certs=args.client_ca,
        ssl_cert_reqs=ssl.CERT_REQUIRED if args.client_ca else ssl.CERT_NONE,
        proxy_headers=False,
        workers=1,
        log_level="info",
    )


if __name__ == "__main__":
    main()
