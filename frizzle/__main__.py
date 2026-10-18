import argparse
import sys


def _run_eval(provider_id: str | None, only: int | None) -> int:
    import json
    from datetime import datetime, timezone

    from frizzle import paths
    from frizzle.config import ConfigError, load_config
    from frizzle.evalrun import load_cases, result_to_dict, run_eval, score
    from frizzle.episodes import load_episodes
    from frizzle.llm import LLMClient, LLMUnavailable
    from frizzle.pipeline import load_prompts

    try:
        cfg = load_config(paths.config_path())
    except ConfigError as e:
        print(f"config error: {e}")
        return 0

    cases = load_cases(paths.ROOT / "evals" / "cases.toml")
    first = 1
    if only is not None:
        if not 1 <= only <= len(cases):
            print(f"--only {only} is out of range (1..{len(cases)})")
            return 0
        cases = cases[only - 1 : only]
        first = only

    try:
        provider = cfg.provider(provider_id if provider_id is not None else cfg.default_provider)
    except KeyError:
        print(f"unknown provider '{provider_id}'")
        return 0

    llm = LLMClient(provider, paths.log_path())
    try:
        model = llm.model_name()
    except LLMUnavailable:
        model = None

    results = run_eval(
        cases,
        llm,
        cfg,
        load_prompts(paths.content_dir()),
        load_episodes(paths.content_dir() / "episodes.json"),
        first=first,
    )

    for r in results:
        status = "PASS" if r.passed else "FAIL"
        kind = r.kind or "none"
        source = r.source or "none"
        words = len(r.answer.split())
        episode = r.episode_id or "none"
        print(
            f"#{r.number} {status} kind={kind} (want {', '.join(r.kinds)}) "
            f"source={source} words={words} episode={episode} ms={r.ms_classify}+{r.ms_answer}"
        )
        if r.unavailable:
            print("  (no answer: model unavailable)")
        else:
            for line in r.answer.splitlines():
                print(f"  {line}")
        for point in r.rubric:
            print(f"  [ ] {point}")

    passed, total = score(results)
    print(f"Score: {passed}/{total} checks")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out_dir = paths.ROOT / "data" / "evals"
    out_path = out_dir / f"{stamp}.json"
    payload = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "provider": provider.id,
        "model": model,
        "score": {"passed": passed, "total": total},
        "cases": [result_to_dict(r) for r in results],
    }
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        print(f"could not write {out_path}: {e}")
    else:
        print(f"wrote {out_path}")
    return 0


def _run_export(days: int, limit: int, out: str | None) -> int:
    from datetime import datetime, timedelta, timezone
    from pathlib import Path

    from frizzle import paths
    from frizzle.export import render_export
    from frizzle.store import Store

    now = datetime.now(timezone.utc)
    turns = Store(paths.db_path()).turns_since(now - timedelta(days=days), limit)
    text = render_export(turns, now=now, days=days)
    if out is None:
        out = str(paths.ROOT / "data" / "exports" / f"answers-{now.strftime('%Y%m%d')}.md")
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"Wrote {len(turns)} answers to {path}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="frizzle")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="run the dev server")
    serve.add_argument("--port", type=int, default=None)
    ev = sub.add_parser("eval", help="run the eval set")
    ev.add_argument("--provider", default=None)
    ev.add_argument("--only", type=int, default=None)
    ex = sub.add_parser("export", help="export recent model answers for fact-checking")
    ex.add_argument("--days", type=int, default=7)
    ex.add_argument("--limit", type=int, default=500)
    ex.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    if args.command == "serve":
        from frizzle import paths
        from frizzle.app import create_app
        from frizzle.config import load_config

        cfg = load_config(paths.config_path())
        app = create_app()
        app.run(host="0.0.0.0", port=args.port if args.port is not None else cfg.port)
        return 0

    if args.command == "eval":
        return _run_eval(args.provider, args.only)

    if args.command == "export":
        return _run_export(args.days, args.limit, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
