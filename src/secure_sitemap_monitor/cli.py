"""Monitoring CLI with configuration validation and report output adapters."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from secure_sitemap_monitor import __version__
from secure_sitemap_monitor.config import ConfigError, load_config
from secure_sitemap_monitor.demo import create_demo_report
from secure_sitemap_monitor.execution import run_targets
from secure_sitemap_monitor.reporting.console import render_console
from secure_sitemap_monitor.reporting.files import write_report
from secure_sitemap_monitor.reporting.html_report import render_html
from secure_sitemap_monitor.reporting.json_report import render_json
from secure_sitemap_monitor.reporting.models import RunReport

EXIT_OK = 0
EXIT_CHECKS_FAILED = 1
EXIT_USAGE = 2
EXIT_OPERATIONAL = 3
EXIT_INTERRUPTED = 130


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="secure-sitemap-monitor", description="Sitemap monitor tools"
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command")

    validate = subparsers.add_parser("validate-config", help="validate TOML without network access")
    validate.add_argument("--config", required=True, help="path to TOML configuration")

    run = subparsers.add_parser("run", help="monitor configured sitemap targets")
    run.add_argument("--config", required=True, help="path to TOML configuration")
    run.add_argument(
        "--target", action="append", help="target identifier; repeat to select multiple"
    )
    _add_report_options(run)

    demo = subparsers.add_parser(
        "demo", help="run deterministic synthetic monitoring examples offline"
    )
    _add_report_options(demo)
    return parser


def _add_report_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--format", choices=("console", "json", "html"), default="console")
    parser.add_argument("--output", help="write report to this path; parent directory must exist")
    parser.add_argument(
        "--force", action="store_true", help="explicitly allow replacing an existing output"
    )
    parser.add_argument(
        "--quiet", action="store_true", help="show only the final status line (console format)"
    )
    parser.add_argument(
        "--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="WARNING"
    )


def _render(report: RunReport, output_format: str, quiet: bool) -> str:
    if output_format == "json":
        return render_json(report)
    if output_format == "html":
        return render_html(report)
    return render_console(report, quiet=quiet)


def _publish(report: RunReport, args: argparse.Namespace) -> None:
    rendered = _render(report, args.format, args.quiet)
    if args.output:
        write_report(args.output, rendered, overwrite=args.force)
    else:
        sys.stdout.write(rendered)


def _run(args: argparse.Namespace) -> int:
    if args.quiet and args.format != "console":
        print("--quiet is supported only with console format", file=sys.stderr)
        return EXIT_USAGE
    try:
        config = load_config(args.config)
    except ConfigError as error:
        print(f"Invalid configuration: {error}", file=sys.stderr)
        return EXIT_USAGE
    selected_ids = args.target or [target.identifier for target in config.targets]
    if len(selected_ids) != len(set(selected_ids)):
        print("Duplicate target selection", file=sys.stderr)
        return EXIT_USAGE
    selected_set = set(selected_ids)
    by_id = {target.identifier for target in config.targets}
    unknown = next((identifier for identifier in selected_ids if identifier not in by_id), None)
    if unknown is not None:
        print("Unknown target identifier", file=sys.stderr)
        return EXIT_USAGE
    selected_ids = [
        target.identifier for target in config.targets if target.identifier in selected_set
    ]
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        stream=sys.stderr,
        format="%(levelname)s %(message)s",
    )
    try:
        report = run_targets(config, selected_ids)
    except ValueError as error:
        print(str(error).capitalize(), file=sys.stderr)
        return EXIT_USAGE
    try:
        _publish(report, args)
    except (OSError, ValueError) as error:
        print(f"Could not write report: {error}", file=sys.stderr)
        return EXIT_OPERATIONAL
    return EXIT_OK if report.status.value == "HEALTHY" else EXIT_CHECKS_FAILED


def _demo(args: argparse.Namespace) -> int:
    if args.quiet and args.format != "console":
        print("--quiet is supported only with console format", file=sys.stderr)
        return EXIT_USAGE
    try:
        report = create_demo_report()
        _publish(report, args)
    except (OSError, ValueError) as error:
        print(f"Could not create demonstration report: {error}", file=sys.stderr)
        return EXIT_OPERATIONAL
    return EXIT_OK if report.status.value == "HEALTHY" else EXIT_CHECKS_FAILED


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "validate-config":
            try:
                load_config(args.config)
            except ConfigError as error:
                print(f"Invalid configuration: {error}", file=sys.stderr)
                return EXIT_USAGE
            print("Configuration is valid.")
            return EXIT_OK
        if args.command == "run":
            return _run(args)
        if args.command == "demo":
            return _demo(args)
        parser.print_help()
        return EXIT_OK
    except KeyboardInterrupt:
        print("Monitoring interrupted", file=sys.stderr)
        return EXIT_INTERRUPTED
    except Exception:
        logging.getLogger(__name__).error("unexpected_cli_operational_failure")
        print("Operational failure; details omitted from user output", file=sys.stderr)
        return EXIT_OPERATIONAL


if __name__ == "__main__":
    raise SystemExit(main())
