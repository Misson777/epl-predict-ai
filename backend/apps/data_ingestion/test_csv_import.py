import csv
from io import StringIO
import tempfile
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management import call_command, CommandError
from django.test import TestCase

from .models import CSVImportRun, Competition, Match, Season, Team, TeamAlias
from .services.csv_import import CSVImportError, import_epl_csv


class HistoricalCSVImportTests(TestCase):
    headers = [
        "Date",
        "Time",
        "HomeTeam",
        "AwayTeam",
        "FTHG",
        "FTAG",
        "HTHG",
        "HTAG",
    ]

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.directory = Path(self.temp_dir.name)

    def write_csv(self, filename, headers=None, rows=None):
        path = self.directory / filename
        with path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(headers or self.headers)
            writer.writerows(rows or [])
        return path

    @staticmethod
    def valid_row(**overrides):
        row = {
            "Date": "2025-08-16",
            "Time": "12:30",
            "HomeTeam": "Northbridge FC",
            "AwayTeam": "Harbor United",
            "FTHG": "2",
            "FTAG": "1",
            "HTHG": "1",
            "HTAG": "0",
        }
        row.update(overrides)
        return row

    def row_values(self, row):
        return [row[header] for header in self.headers]

    def test_imports_scores_and_local_kickoff_as_aware_utc(self):
        path = self.write_csv(
            "matches.csv",
            rows=[self.row_values(self.valid_row())],
        )

        summary = import_epl_csv(path, "2025-2026")

        match = Match.objects.get()
        self.assertEqual((summary.created, summary.failed), (1, 0))
        self.assertEqual(match.full_time_home_goals, 2)
        self.assertEqual(match.half_time_away_goals, 0)
        self.assertEqual(match.kickoff_at.isoformat(), "2025-08-16T11:30:00+00:00")
        self.assertTrue(match.source_import_id)
        self.assertEqual(summary.import_run.outcome, CSVImportRun.Outcome.SUCCEEDED)

    def test_missing_required_headers_is_fatal_and_recorded(self):
        path = self.write_csv(
            "missing.csv",
            headers=["Date", "HomeTeam", "AwayTeam"],
            rows=[["2025-08-16", "Northbridge FC", "Harbor United"]],
        )

        with self.assertRaises(CSVImportError):
            import_epl_csv(path, "2025-2026")

        self.assertEqual(Competition.objects.count(), 0)
        run = CSVImportRun.objects.get()
        self.assertEqual(run.outcome, CSVImportRun.Outcome.FAILED)
        self.assertEqual(run.rows_failed, 1)

    def test_invalid_date_and_score_rows_are_reported_without_importing_them(self):
        rows = [
            self.row_values(self.valid_row(Date="not-a-date")),
            self.row_values(self.valid_row(FTHG="-1")),
            self.row_values(self.valid_row())[:4],
            self.row_values(self.valid_row(HomeTeam="Northbridge FC", AwayTeam="Harbor United")),
        ]
        path = self.write_csv("mixed.csv", rows=rows)

        summary = import_epl_csv(path, "2025-2026")

        self.assertEqual((summary.created, summary.failed), (1, 3))
        self.assertEqual(summary.import_run.outcome, CSVImportRun.Outcome.PARTIAL)
        self.assertEqual(Match.objects.count(), 1)
        self.assertIn("invalid match date", summary.errors[0])
        self.assertIn("non-negative whole numbers", summary.errors[1])
        self.assertIn("missing one or more column values", summary.errors[2])

    def test_mapping_resolves_explicit_alias_to_canonical_team(self):
        mapping_path = self.write_csv(
            "teams.csv",
            headers=["source_name", "canonical_name"],
            rows=[["N. Bridge", "Northbridge FC"]],
        )
        path = self.write_csv(
            "mapped.csv",
            rows=[
                self.row_values(
                    self.valid_row(HomeTeam="N. Bridge")
                )
            ],
        )

        summary = import_epl_csv(
            path,
            "2025-2026",
            team_mapping_path=mapping_path,
        )

        match = Match.objects.get()
        alias = TeamAlias.objects.get()
        self.assertEqual(summary.created, 1)
        self.assertEqual(match.home_team.canonical_name, "Northbridge FC")
        self.assertEqual(alias.team_id, match.home_team_id)
        self.assertEqual(alias.name, "N. Bridge")

    def test_conflicting_mapping_rows_are_fatal(self):
        mapping_path = self.write_csv(
            "ambiguous.csv",
            headers=["source_name", "canonical_name"],
            rows=[
                ["United", "Northbridge FC"],
                [" united ", "Harbor United"],
            ],
        )
        path = self.write_csv("matches.csv", rows=[])

        with self.assertRaises(CSVImportError):
            import_epl_csv(
                path,
                "2025-2026",
                team_mapping_path=mapping_path,
            )

        self.assertEqual(Team.objects.count(), 0)
        self.assertEqual(CSVImportRun.objects.get().outcome, CSVImportRun.Outcome.FAILED)

    def test_duplicate_rows_and_reimport_are_idempotent(self):
        row = self.row_values(self.valid_row())
        path = self.write_csv("repeat.csv", rows=[row, row])

        first = import_epl_csv(path, "2025-2026")
        second = import_epl_csv(path, "2025-2026")

        self.assertEqual((first.created, first.skipped), (1, 1))
        self.assertEqual((second.created, second.skipped), (0, 2))
        self.assertEqual(Match.objects.count(), 1)
        self.assertEqual(Team.objects.count(), 2)

    def test_conflicting_existing_result_is_kept_and_reported(self):
        path = self.write_csv(
            "result.csv",
            rows=[self.row_values(self.valid_row())],
        )
        import_epl_csv(path, "2025-2026")
        path = self.write_csv(
            "result.csv",
            rows=[self.row_values(self.valid_row(FTHG="3"))],
        )

        summary = import_epl_csv(path, "2025-2026")

        self.assertEqual(summary.failed, 1)
        self.assertIn("existing results were kept", summary.errors[0])
        self.assertEqual(Match.objects.get().full_time_home_goals, 2)

    def test_dry_run_rolls_back_domain_data_but_records_run_summary(self):
        path = self.write_csv(
            "dry.csv",
            rows=[self.row_values(self.valid_row())],
        )

        summary = import_epl_csv(path, "2025-2026", dry_run=True)

        self.assertEqual(summary.created, 1)
        self.assertEqual(summary.import_run.outcome, CSVImportRun.Outcome.DRY_RUN)
        self.assertEqual(Match.objects.count(), 0)
        self.assertEqual(Team.objects.count(), 0)
        self.assertEqual(Season.objects.count(), 0)

    def test_fatal_mapping_conflict_rolls_back_domain_changes(self):
        old_team = Team.objects.create(canonical_name="Old Canonical")
        TeamAlias.objects.create(team=old_team, name="N. Bridge")
        mapping_path = self.write_csv(
            "conflict.csv",
            headers=["source_name", "canonical_name"],
            rows=[["N. Bridge", "New Canonical"]],
        )
        path = self.write_csv(
            "matches.csv",
            rows=[self.row_values(self.valid_row(HomeTeam="N. Bridge"))],
        )

        with self.assertRaises(CSVImportError):
            import_epl_csv(
                path,
                "2025-2026",
                team_mapping_path=mapping_path,
            )

        self.assertEqual(Competition.objects.count(), 0)
        self.assertFalse(Team.objects.filter(canonical_name="New Canonical").exists())
        self.assertEqual(Team.objects.count(), 1)
        self.assertEqual(CSVImportRun.objects.get().outcome, CSVImportRun.Outcome.FAILED)

    def test_file_read_failure_rolls_back_prior_rows(self):
        path = self.directory / "invalid-encoding.csv"
        header = ",".join(self.headers).encode("utf-8")
        row = ",".join(self.row_values(self.valid_row())).encode("utf-8")
        path.write_bytes(header + b"\n" + row + b"\n\xff\n")

        with self.assertRaises(CSVImportError):
            import_epl_csv(path, "2025-2026")

        self.assertEqual(Match.objects.count(), 0)
        self.assertEqual(Team.objects.count(), 0)
        run = CSVImportRun.objects.get()
        self.assertEqual(run.outcome, CSVImportRun.Outcome.FAILED)
        self.assertEqual(run.rows_created, 0)
        self.assertEqual(run.rows_failed, 1)

    def test_model_validation_rejects_self_play_duplicate_fixture_and_negative_goals(
        self,
    ):
        competition = Competition.objects.create(
            name="English Premier League",
            code="PL",
            country="England",
        )
        season = Season.objects.create(
            competition=competition,
            name="2025-2026",
            start_year=2025,
            end_year=2026,
        )
        team = Team.objects.create(canonical_name="Northbridge FC")
        opponent = Team.objects.create(canonical_name="Harbor United")
        match = Match(
            competition=competition,
            season=season,
            home_team=team,
            away_team=team,
            match_date="2025-08-16",
        )
        with self.assertRaises(ValidationError):
            match.full_clean()

        first = Match(
            competition=competition,
            season=season,
            home_team=team,
            away_team=opponent,
            match_date="2025-08-16",
            full_time_home_goals=1,
            full_time_away_goals=0,
        )
        first.full_clean()
        first.save()
        duplicate = Match(
            competition=competition,
            season=season,
            home_team=team,
            away_team=opponent,
            match_date="2025-08-23",
        )
        with self.assertRaises(ValidationError):
            duplicate.full_clean()

        invalid_score = Match(
            competition=competition,
            season=season,
            home_team=opponent,
            away_team=team,
            match_date="2025-08-16",
            full_time_home_goals=-1,
            full_time_away_goals=0,
        )
        with self.assertRaises(ValidationError):
            invalid_score.full_clean()

    def test_management_command_rejects_non_csv_paths(self):
        path = self.directory / "matches.txt"
        path.write_text("not a CSV", encoding="utf-8")

        with self.assertRaises(CommandError):
            call_command(
                "import_epl_csv",
                str(path),
                season="2025-2026",
            )

    def test_management_command_prints_import_summary(self):
        path = self.write_csv(
            "command.csv",
            rows=[self.row_values(self.valid_row())],
        )
        output = StringIO()

        call_command(
            "import_epl_csv",
            str(path),
            season="2025-2026",
            stdout=output,
        )

        self.assertIn("created=1", output.getvalue())
        self.assertIn("outcome=succeeded", output.getvalue())

    def test_management_command_exits_nonzero_for_invalid_rows(self):
        path = self.write_csv(
            "invalid-row.csv",
            rows=[
                self.row_values(self.valid_row()),
                self.row_values(self.valid_row(Date="invalid")),
            ],
        )
        output = StringIO()

        with self.assertRaises(CommandError):
            call_command(
                "import_epl_csv",
                str(path),
                season="2025-2026",
                stdout=output,
                stderr=StringIO(),
            )

        self.assertIn("failed=1", output.getvalue())
        self.assertEqual(Match.objects.count(), 1)
