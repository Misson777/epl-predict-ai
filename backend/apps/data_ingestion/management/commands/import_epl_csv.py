from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.data_ingestion.services.csv_import import (
    CSVImportError,
    import_epl_csv,
)


class Command(BaseCommand):
    help = "Import historical or scheduled EPL matches from a CSV file."

    def add_arguments(self, parser):
        parser.add_argument("csv_file", help="Path to the match CSV file.")
        parser.add_argument(
            "--season",
            required=True,
            help="Season identifier in YYYY-YYYY format.",
        )
        parser.add_argument(
            "--team-mapping",
            help="Optional CSV with source_name,canonical_name columns.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate and summarize without persisting match data.",
        )

    def handle(self, *_args, **options):
        del _args
        csv_path = Path(options["csv_file"])
        if csv_path.suffix.lower() != ".csv":
            raise CommandError("Match CSV file must have a .csv extension.")
        if not csv_path.is_file():
            raise CommandError("Match CSV file does not exist or is not a file.")

        try:
            summary = import_epl_csv(
                csv_path,
                options["season"],
                dry_run=options["dry_run"],
                team_mapping_path=options["team_mapping"],
            )
        except CSVImportError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            "Import summary: "
            f"created={summary.created}, "
            f"updated={summary.updated}, "
            f"skipped={summary.skipped}, "
            f"failed={summary.failed}, "
            f"outcome={summary.import_run.outcome}"
        )
        for error in summary.errors:
            self.stderr.write(error)
        if summary.errors_truncated:
            self.stderr.write("Additional row errors were omitted.")

        if summary.failed:
            raise CommandError(
                f"Import finished with {summary.failed} invalid row(s)."
            )
