import json
import tempfile
from pathlib import Path

from controller.config import Settings
from controller.main import create_app


def main():
    with tempfile.TemporaryDirectory() as directory:
        settings = Settings(
            data_dir=Path(directory),
            bridge_url="https://localhost:9443",
            bridge_key_id="controller",
            bridge_secret="x" * 32,
            grant_secret="g" * 32,
            session_secret="s" * 32,
            ca_file="unused",
            keys={},
            users={},
            networks=["127.0.0.0/8"],
            origin="https://localhost:8443",
        )
        app = create_app(settings, orchestrator_enabled=False)
        document = app.openapi()
        Path("docs").mkdir(exist_ok=True)
        Path("docs/openapi.json").write_text(json.dumps(document, indent=2) + "\n")
        app.state.replay.db.close()
        app.state.db.kw["bind"].dispose()


if __name__ == "__main__":
    main()
