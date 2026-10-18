from datetime import datetime, timezone


def _stamp(now: datetime) -> str:
    if now.tzinfo is not None:
        now = now.astimezone(timezone.utc)
    return now.strftime("%Y-%m-%d %H:%M")


def render_export(turns: list[dict], *, now: datetime, days: int) -> str:
    lines = [
        f"# Ask Ms. Frizzle answers, last {days} days (exported {_stamp(now)} UTC)",
        "",
        "For each answer below, reply with its number and ok / check / wrong, plus one short note for check or wrong.",
        "Judge facts only; the answers are meant to be short and simple for kids aged 5 to 11.",
    ]
    if not turns:
        lines += ["", "No answers in this period."]
    else:
        for i, t in enumerate(turns, start=1):
            lines += [
                "",
                f"## {i}. {t['question']}",
                f"{t['created_at']} · {t['model']} · turn {t['id']}",
                "",
                t["answer"],
            ]
    return "\n".join(lines) + "\n"
