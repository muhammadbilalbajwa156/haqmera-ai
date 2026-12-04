"""Benchmark routing latency and observed model usage per scenario category."""

import argparse

from evaluations.reporting import write_reports
from evaluations.run_routing_eval import add_routing_options, category_table, group_rows, performance, run_collection


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    add_routing_options(cli, default_split="dev")
    cli.set_defaults(limit_per_category=1)
    cli.add_argument("--repeats", type=int, default=1)
    args = cli.parse_args()
    if args.repeats < 1:
        cli.error("--repeats must be positive")
    rows, model = run_collection(cli, args, repeats=args.repeats)
    categories = {
        key: performance(items) | {"failed": sum(row.failed for row in items)}
        for key, items in group_rows(rows, "category")
    }
    report = {
        "mode": args.mode,
        "split": args.split,
        "router_model": model,
        "repeats": args.repeats,
        "overall": performance(rows) | {"failed": sum(row.failed for row in rows)},
        "by_category": categories,
    }
    markdown = (
        f"# Routing benchmark\n\nMode **{args.mode}**, split **{args.split}**, repeats **{args.repeats}**.\n\n"
        f"{report['overall']['failed']} failed calls out of {len(rows)} scenarios.\n\n"
        f"{category_table(categories, include_accuracy=False)}"
    )
    for path in write_reports(args.output, "routing-benchmark", report, markdown):
        print(path)


if __name__ == "__main__":
    main()
