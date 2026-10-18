import argparse
import sys


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="frizzle")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="run the dev server")
    serve.add_argument("--port", type=int, default=None)
    ev = sub.add_parser("eval", help="run the eval set")
    ev.add_argument("--provider", default=None)
    ev.add_argument("--only", type=int, default=None)
    args = parser.parse_args(argv)

    if args.command == "serve":
        from frizzle import paths
        from frizzle.app import create_app
        from frizzle.config import load_config

        cfg = load_config(paths.config_path())
        app = create_app()
        app.run(host="0.0.0.0", port=args.port if args.port is not None else cfg.port)
        return 0

    print("eval is not built yet (story #9)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
