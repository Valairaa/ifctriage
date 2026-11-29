"""Command line: ``ifctriage serve`` and ``ifctriage example``."""

import argparse
import logging
import threading
import webbrowser
from pathlib import Path

import uvicorn


def _serve(args: argparse.Namespace) -> None:
    from ifctriage.server.app import create_app
    from ifctriage.server.llm_settings import LlmSettings

    llm = LlmSettings()
    if args.llm_provider or args.llm_model or args.llm_base_url:
        # Keys only come from environment variables here, never from the shell
        # history.
        llm.update(
            args.llm_provider or "local", args.llm_model or "", args.llm_base_url, None
        )
    app = create_app(profiles_dir=args.profiles, work_dir=args.work_dir, llm=llm)
    url = f"http://{args.host}:{args.port}"
    if args.open:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    logging.getLogger(__name__).info("IfcTriage on %s", url)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


def _example(args: argparse.Namespace) -> None:
    from ifctriage.example import write_example_model

    path = write_example_model(args.path, args.schema)
    print(f"Beispielmodell ({args.schema}) geschrieben: {path}")


def main(argv: list[str] | None = None) -> None:
    """Entry point of the ``ifctriage`` command."""
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    parser = argparse.ArgumentParser(prog="ifctriage", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="Start the local web app")
    # Localhost only by default: models never leave the machine.
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--profiles", type=Path, help="Extra directory of YAML profiles")
    serve.add_argument("--work-dir", type=Path, help="Directory for session files")
    serve.add_argument("--open", action="store_true", help="Open the browser")
    serve.add_argument(
        "--llm-provider",
        choices=["local", "openai", "google", "anthropic"],
        help="Preset the language model provider (keys from environment variables)",
    )
    serve.add_argument("--llm-model", help="Preset the language model")
    serve.add_argument(
        "--llm-base-url", help="Endpoint, e.g. http://localhost:1234/v1 (LM Studio)"
    )
    serve.set_defaults(handler=_serve)

    example = commands.add_parser("example", help="Write the example IFC model")
    example.add_argument("path", type=Path, nargs="?", default=Path("beispiel.ifc"))
    example.add_argument(
        "--schema", choices=["IFC2X3", "IFC4", "IFC4X3"], default="IFC4"
    )
    example.set_defaults(handler=_example)

    args = parser.parse_args(argv)
    args.handler(args)


if __name__ == "__main__":
    main()
