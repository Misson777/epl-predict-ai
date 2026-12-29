import csv
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone as datetime_timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction

from ..models import CSVImportRun, Competition, Match, Season, Team, TeamAlias
from ..team_names import clean_team_name, normalize_team_name

ERROR_LIMIT = 100
COMPETITION_CODE = "PL"
COMPETITION_NAME = "English Premier League"
COMPETITION_COUNTRY = "England"
LONDON_TIME_ZONE = ZoneInfo("Europe/London")


class CSVImportError(Exception):
    """Fatal CSV import or configuration error safe to show to the operator."""


class CSVRowError(Exception):
    """A single CSV row is invalid and can be skipped."""


@dataclass
class CSVImportSummary:
    import_run: CSVImportRun
    created: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)
    errors_truncated: bool = False

    def add_error(self, message: str) -> None:
        self.failed += 1
        if len(self.errors) < ERROR_LIMIT:
            self.errors.append(message)
        else:
            self.errors_truncated = True


def _validate_csv_path(path: Path, label: str) -> Path:
    path = Path(path)
    if path.suffix.lower() != ".csv":
        raise CSVImportError(f"{label} must have a .csv extension.")
    if not path.is_file():
        raise CSVImportError(f"{label} does not exist or is not a file.")
    return path


def _parse_season(season_name: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d{4})-(\d{4})", season_name.strip())
    if match is None:
        raise CSVImportError("Season must use the YYYY-YYYY format.")
    start_year, end_year = (int(value) for value in match.groups())
    if end_year != start_year + 1:
        raise CSVImportError("EPL season end year must immediately follow start year.")
    return start_year, end_year


def _header_key(value: str) -> str:
    return re.sub(r"[\s_-]+", "", value).casefold()


def _column_map(fieldnames: list[str] | None) -> dict[str, str]:
    if not fieldnames:
        raise CSVImportError("CSV file is missing a header row.")

    normalized_headers = {}
    for header in fieldnames:
        if header is None:
            continue
        key = _header_key(header.strip())
        if key in normalized_headers:
            raise CSVImportError("CSV file contains duplicate column headers.")
        normalized_headers[key] = header

    required = ("date", "hometeam", "awayteam", "fthg", "ftag")
    missing = [header for header in required if header not in normalized_headers]
    if missing:
        raise CSVImportError(
            "CSV file is missing required columns: " + ", ".join(missing) + "."
        )

    if ("hthg" in normalized_headers) != ("htag" in normalized_headers):
        raise CSVImportError("HTHG and HTAG columns must be provided together.")

    return normalized_headers


def _mapping_headers(fieldnames: list[str] | None) -> dict[str, str]:
    if not fieldnames:
        raise CSVImportError("Team mapping CSV is missing a header row.")
    normalized_headers = {}
    for header in fieldnames:
        if header is None:
            continue
        key = _header_key(header.strip())
        if key in normalized_headers:
            raise CSVImportError("Team mapping CSV contains duplicate column headers.")
        normalized_headers[key] = header
    required = ("sourcename", "canonicalname")
    missing = [header for header in required if header not in normalized_headers]
    if missing:
        raise CSVImportError(
            "Team mapping CSV is missing required columns: "
            + ", ".join(missing)
            + "."
        )
    return normalized_headers


def _read_team_mappings(path: Path | None) -> list[tuple[str, str]]:
    if path is None:
        return []
    path = _validate_csv_path(path, "Team mapping file")
    mappings = {}
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            headers = _mapping_headers(reader.fieldnames)
            for row_number, row in enumerate(reader, start=2):
                source_name = clean_team_name(row.get(headers["sourcename"]) or "")
                canonical_name = clean_team_name(
                    row.get(headers["canonicalname"]) or ""
                )
                if not source_name or not canonical_name or None in row:
                    raise CSVImportError(
                        f"Team mapping row {row_number} must contain one source "
                        "and one canonical name."
                    )
                source_key = normalize_team_name(source_name)
                canonical_key = normalize_team_name(canonical_name)
                if not source_key or not canonical_key:
                    raise CSVImportError(
                        f"Team mapping row {row_number} contains an invalid name."
                    )
                previous = mappings.get(source_key)
                if (
                    previous is not None
                    and normalize_team_name(previous[1]) != canonical_key
                ):
                    raise CSVImportError(
                        f"Team mapping row {row_number} makes a source name ambiguous."
                    )
                mappings[source_key] = (source_name, canonical_name)
    except (OSError, UnicodeError, csv.Error) as exc:
        raise CSVImportError("Team mapping CSV could not be read.") from exc

    return [
        (source_name, canonical_name)
        for source_name, canonical_name in mappings.values()
    ]


def _parse_match_date(value: str) -> date:
    value = value.strip()
    for date_format in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, date_format).date()
        except ValueError:
            continue
    raise CSVRowError("invalid match date; use YYYY-MM-DD or DD/MM/YYYY")


def _parse_kickoff(value: str, match_date: date) -> datetime | None:
    value = value.strip()
    if not value:
        return None

    kickoff = None
    for time_format in ("%H:%M", "%H:%M:%S"):
        try:
            kickoff = datetime.strptime(value, time_format).time()
            break
        except ValueError:
            continue
    if kickoff is None:
        raise CSVRowError("invalid kickoff time; use HH:MM or HH:MM:SS")

    local_datetime = datetime.combine(
        match_date,
        kickoff,
        tzinfo=LONDON_TIME_ZONE,
    )
    return local_datetime.astimezone(datetime_timezone.utc)


def _parse_goal_pair(
    home_value: str,
    away_value: str,
    label: str,
) -> tuple[int | None, int | None]:
    home_value = home_value.strip()
    away_value = away_value.strip()
    if not home_value and not away_value:
        return None, None
    if not home_value or not away_value:
        raise CSVRowError(f"{label} home and away goals must both be provided.")
    if not home_value.isdecimal() or not away_value.isdecimal():
        raise CSVRowError(f"{label} goals must be non-negative whole numbers.")

    home_goals, away_goals = int(home_value), int(away_value)
    if max(home_goals, away_goals) > 32767:
        raise CSVRowError(f"{label} goals exceed the supported range.")
    return home_goals, away_goals


def _read_row(row: dict, columns: dict[str, str]) -> dict:
    def value(column: str) -> str:
        header = columns.get(column)
        return (row.get(header) or "").strip() if header else ""

    if None in row:
        raise CSVRowError("row contains more values than the header.")
    if any(value is None for value in row.values()):
        raise CSVRowError("row is missing one or more column values.")

    home_name = clean_team_name(value("hometeam"))
    away_name = clean_team_name(value("awayteam"))
    if not home_name or not away_name:
        raise CSVRowError("home and away team names are required.")

    match_date = _parse_match_date(value("date"))
    kickoff_at = _parse_kickoff(value("time"), match_date)
    full_time = _parse_goal_pair(value("fthg"), value("ftag"), "Full-time")
    half_time = _parse_goal_pair(value("hthg"), value("htag"), "Half-time")

    if half_time != (None, None):
        if full_time == (None, None):
            raise CSVRowError("half-time goals cannot be given without full-time goals.")
        if half_time[0] > full_time[0] or half_time[1] > full_time[1]:
            raise CSVRowError("half-time goals cannot exceed full-time goals.")

    return {
        "home_name": home_name,
        "away_name": away_name,
        "match_date": match_date,
        "kickoff_at": kickoff_at,
        "full_time_home_goals": full_time[0],
        "full_time_away_goals": full_time[1],
        "half_time_home_goals": half_time[0],
        "half_time_away_goals": half_time[1],
    }


def _get_or_create_competition() -> Competition:
    competition, _ = Competition.objects.get_or_create(
        code=COMPETITION_CODE,
        defaults={
            "name": COMPETITION_NAME,
            "country": COMPETITION_COUNTRY,
        },
    )
    return competition


def _get_or_create_season(
    competition: Competition,
    season_name: str,
    start_year: int,
    end_year: int,
) -> Season:
    season, created = Season.objects.get_or_create(
        competition=competition,
        name=season_name,
        defaults={"start_year": start_year, "end_year": end_year},
    )
    if not created and (season.start_year, season.end_year) != (start_year, end_year):
        raise CSVImportError("Existing season identifier has conflicting years.")
    return season


def _install_team_mappings(mappings: list[tuple[str, str]]) -> None:
    for source_name, canonical_name in mappings:
        source_key = normalize_team_name(source_name)
        canonical_key = normalize_team_name(canonical_name)
        canonical_team = Team.objects.filter(normalized_name=canonical_key).first()
        if canonical_team is None:
            if TeamAlias.objects.filter(normalized_name=canonical_key).exists():
                raise CSVImportError(
                    "Team mapping canonical names must reference a canonical team."
                )
            canonical_team = Team(canonical_name=canonical_name)
            try:
                canonical_team.full_clean()
            except ValidationError as exc:
                raise CSVImportError("Team mapping canonical name is invalid.") from exc
            canonical_team.save()

        canonical_source = Team.objects.filter(normalized_name=source_key).first()
        if canonical_source and canonical_source.pk != canonical_team.pk:
            raise CSVImportError("Team mapping conflicts with an existing team name.")

        existing_alias = TeamAlias.objects.filter(normalized_name=source_key).first()
        if existing_alias and existing_alias.team_id != canonical_team.pk:
            raise CSVImportError("Team mapping conflicts with an existing alias.")
        if source_key == canonical_team.normalized_name or existing_alias:
            continue

        alias = TeamAlias(team=canonical_team, name=source_name)
        try:
            alias.full_clean()
        except ValidationError as exc:
            raise CSVImportError("Team mapping source name is invalid.") from exc
        alias.save()


def _resolve_team(name: str) -> Team:
    normalized_name = normalize_team_name(name)
    canonical = Team.objects.filter(normalized_name=normalized_name).first()
    alias = (
        TeamAlias.objects.select_related("team")
        .filter(normalized_name=normalized_name)
        .first()
    )
    if canonical and alias and canonical.pk != alias.team_id:
        raise CSVRowError("team name matches conflicting canonical and alias records.")
    if alias:
        return alias.team
    if canonical:
        return canonical
    if not normalized_name:
        raise CSVRowError("team name cannot be normalized.")

    team = Team(canonical_name=name)
    try:
        team.full_clean()
    except ValidationError as exc:
        raise CSVRowError("team name failed validation.") from exc
    team.save()
    return team


def _scores_conflict(existing: Match, values: dict) -> bool:
    score_fields = (
        ("full_time_home_goals", "full_time_away_goals"),
        ("half_time_home_goals", "half_time_away_goals"),
    )
    for home_field, away_field in score_fields:
        existing_pair = (getattr(existing, home_field), getattr(existing, away_field))
        incoming_pair = (values[home_field], values[away_field])
        if (
            existing_pair != (None, None)
            and incoming_pair != (None, None)
            and existing_pair != incoming_pair
        ):
            return True
    return False


def _import_match(
    values: dict,
    competition: Competition,
    season: Season,
    import_run: CSVImportRun,
    row_number: int,
) -> str:
    home_team = _resolve_team(values["home_name"])
    away_team = _resolve_team(values["away_name"])
    if home_team.pk == away_team.pk:
        raise CSVRowError("home and away teams resolve to the same team.")

    lookup = {
        "competition": competition,
        "season": season,
        "home_team": home_team,
        "away_team": away_team,
    }
    existing = Match.objects.select_for_update().filter(**lookup).first()
    match_values = {
        "match_date": values["match_date"],
        "kickoff_at": values["kickoff_at"],
        "full_time_home_goals": values["full_time_home_goals"],
        "full_time_away_goals": values["full_time_away_goals"],
        "half_time_home_goals": values["half_time_home_goals"],
        "half_time_away_goals": values["half_time_away_goals"],
    }

    if existing is None:
        match = Match(
            **lookup,
            **match_values,
            source_import=import_run,
            source_row_number=row_number,
        )
        try:
            match.full_clean()
        except ValidationError as exc:
            raise CSVRowError("match failed model validation.") from exc
        match.save()
        return "created"

    if _scores_conflict(existing, match_values):
        raise CSVRowError(
            "incoming results conflict with existing scores; existing results were kept."
        )

    if match_values["kickoff_at"] is None:
        match_values["kickoff_at"] = existing.kickoff_at
    for field_name in (
        "full_time_home_goals",
        "full_time_away_goals",
        "half_time_home_goals",
        "half_time_away_goals",
    ):
        if match_values[field_name] is None:
            match_values[field_name] = getattr(existing, field_name)

    changed = any(
        getattr(existing, field_name) != value
        for field_name, value in match_values.items()
    )
    if not changed:
        return "skipped"

    for field_name, value in match_values.items():
        setattr(existing, field_name, value)
    existing.source_import = import_run
    existing.source_row_number = row_number
    try:
        existing.full_clean()
    except ValidationError as exc:
        raise CSVRowError("match update failed model validation.") from exc
    existing.save()
    return "updated"


def _finalize_run(
    import_run: CSVImportRun,
    summary: CSVImportSummary,
    outcome: str,
) -> None:
    import_run.outcome = outcome
    import_run.rows_created = summary.created
    import_run.rows_updated = summary.updated
    import_run.rows_skipped = summary.skipped
    import_run.rows_failed = summary.failed
    import_run.errors = summary.errors
    import_run.errors_truncated = summary.errors_truncated
    import_run.save(
        update_fields=[
            "outcome",
            "rows_created",
            "rows_updated",
            "rows_skipped",
            "rows_failed",
            "errors",
            "errors_truncated",
        ]
    )


def import_epl_csv(
    csv_path: str | Path,
    season_name: str,
    *,
    dry_run: bool = False,
    team_mapping_path: str | Path | None = None,
) -> CSVImportSummary:
    csv_path = _validate_csv_path(Path(csv_path), "Match CSV file")
    start_year, end_year = _parse_season(season_name)
    mapping_path = (
        _validate_csv_path(Path(team_mapping_path), "Team mapping file")
        if team_mapping_path is not None
        else None
    )
    import_run = CSVImportRun.objects.create(
        source_filename=csv_path.name,
        dry_run=dry_run,
    )
    summary = CSVImportSummary(import_run=import_run)

    try:
        mappings = _read_team_mappings(mapping_path)
        with csv_path.open("r", encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            columns = _column_map(reader.fieldnames)
            with transaction.atomic():
                competition = _get_or_create_competition()
                season = _get_or_create_season(
                    competition,
                    season_name.strip(),
                    start_year,
                    end_year,
                )
                _install_team_mappings(mappings)

                for row in reader:
                    row_number = reader.line_num
                    if not row or all(
                        value is None or not value.strip() for value in row.values()
                    ):
                        summary.skipped += 1
                        continue
                    try:
                        with transaction.atomic():
                            values = _read_row(row, columns)
                            if values["match_date"].year not in (start_year, end_year):
                                raise CSVRowError(
                                    "match date falls outside the selected season years."
                                )
                            outcome = _import_match(
                                values,
                                competition,
                                season,
                                import_run,
                                row_number,
                            )
                    except CSVRowError as exc:
                        summary.add_error(f"row {row_number}: {exc}")
                        continue

                    if outcome == "created":
                        summary.created += 1
                    elif outcome == "updated":
                        summary.updated += 1
                    else:
                        summary.skipped += 1

                if dry_run:
                    transaction.set_rollback(True)
    except CSVImportError as exc:
        summary.add_error(str(exc))
        _finalize_run(import_run, summary, CSVImportRun.Outcome.FAILED)
        raise
    except (OSError, UnicodeError, csv.Error) as exc:
        summary.created = 0
        summary.updated = 0
        summary.add_error("CSV file could not be read or parsed.")
        _finalize_run(import_run, summary, CSVImportRun.Outcome.FAILED)
        raise CSVImportError("CSV file could not be read or parsed.") from exc
    except DatabaseError as exc:
        summary.created = 0
        summary.updated = 0
        summary.add_error("Database error; no match data from this import was committed.")
        _finalize_run(import_run, summary, CSVImportRun.Outcome.FAILED)
        raise CSVImportError(
            "Database error; no match data from this import was committed."
        ) from exc

    outcome = (
        CSVImportRun.Outcome.DRY_RUN
        if dry_run
        else (
            CSVImportRun.Outcome.PARTIAL
            if summary.failed
            else CSVImportRun.Outcome.SUCCEEDED
        )
    )
    _finalize_run(import_run, summary, outcome)
    return summary
