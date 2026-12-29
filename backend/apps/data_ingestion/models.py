from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from .team_names import clean_team_name, normalize_team_name


class Competition(models.Model):
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=12, unique=True)
    country = models.CharField(max_length=100)

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.code})"


class Season(models.Model):
    competition = models.ForeignKey(
        Competition,
        on_delete=models.PROTECT,
        related_name="seasons",
    )
    name = models.CharField(max_length=20)
    start_year = models.PositiveSmallIntegerField()
    end_year = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["competition", "name"],
                name="season_comp_name_uniq",
            ),
            models.UniqueConstraint(
                fields=["competition", "start_year", "end_year"],
                name="season_comp_years_uniq",
            ),
            models.CheckConstraint(
                condition=Q(end_year__gte=F("start_year")),
                name="season_year_order",
            ),
        ]

    def clean(self):
        super().clean()
        if (
            self.start_year is not None
            and self.end_year is not None
            and self.end_year < self.start_year
        ):
            raise ValidationError(
                {"end_year": "Season end year must not precede its start year."}
            )

    def __str__(self):
        return f"{self.competition.code} {self.name}"


class Team(models.Model):
    canonical_name = models.CharField(max_length=120, unique=True)
    short_name = models.CharField(max_length=60, blank=True)
    normalized_name = models.CharField(
        max_length=120,
        unique=True,
        editable=False,
    )

    def save(self, *args, **kwargs):
        self.canonical_name = clean_team_name(self.canonical_name)
        self.normalized_name = normalize_team_name(self.canonical_name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.canonical_name


class TeamAlias(models.Model):
    team = models.ForeignKey(
        Team,
        on_delete=models.PROTECT,
        related_name="aliases",
    )
    name = models.CharField(max_length=120)
    normalized_name = models.CharField(
        max_length=120,
        unique=True,
        editable=False,
    )

    def save(self, *args, **kwargs):
        self.name = clean_team_name(self.name)
        self.normalized_name = normalize_team_name(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} → {self.team.canonical_name}"


class CSVImportRun(models.Model):
    class Outcome(models.TextChoices):
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        PARTIAL = "partial", "Completed with row errors"
        FAILED = "failed", "Failed"
        DRY_RUN = "dry_run", "Dry run"

    source_filename = models.CharField(max_length=255)
    imported_at = models.DateTimeField(default=timezone.now, editable=False)
    outcome = models.CharField(
        max_length=20,
        choices=Outcome.choices,
        default=Outcome.RUNNING,
    )
    dry_run = models.BooleanField(default=False)
    rows_created = models.PositiveIntegerField(default=0)
    rows_updated = models.PositiveIntegerField(default=0)
    rows_skipped = models.PositiveIntegerField(default=0)
    rows_failed = models.PositiveIntegerField(default=0)
    errors = models.JSONField(default=list, blank=True)
    errors_truncated = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.source_filename} ({self.outcome})"


class Match(models.Model):
    competition = models.ForeignKey(
        Competition,
        on_delete=models.PROTECT,
        related_name="matches",
    )
    season = models.ForeignKey(
        Season,
        on_delete=models.PROTECT,
        related_name="matches",
    )
    home_team = models.ForeignKey(
        Team,
        on_delete=models.PROTECT,
        related_name="home_matches",
    )
    away_team = models.ForeignKey(
        Team,
        on_delete=models.PROTECT,
        related_name="away_matches",
    )
    match_date = models.DateField()
    kickoff_at = models.DateTimeField(null=True, blank=True)
    full_time_home_goals = models.PositiveSmallIntegerField(null=True, blank=True)
    full_time_away_goals = models.PositiveSmallIntegerField(null=True, blank=True)
    half_time_home_goals = models.PositiveSmallIntegerField(null=True, blank=True)
    half_time_away_goals = models.PositiveSmallIntegerField(null=True, blank=True)
    source_import = models.ForeignKey(
        CSVImportRun,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="matches",
    )
    source_row_number = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["match_date", "kickoff_at", "id"]
        indexes = [
            models.Index(fields=["competition", "match_date"]),
            models.Index(fields=["season", "match_date"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["competition", "season", "home_team", "away_team"],
                name="match_fixture_unique",
            ),
            models.CheckConstraint(
                condition=~Q(home_team=F("away_team")),
                name="match_no_self_play",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        full_time_home_goals__isnull=True,
                        full_time_away_goals__isnull=True,
                    )
                    | Q(
                        full_time_home_goals__isnull=False,
                        full_time_away_goals__isnull=False,
                    )
                ),
                name="match_ft_scores_paired",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        half_time_home_goals__isnull=True,
                        half_time_away_goals__isnull=True,
                    )
                    | Q(
                        half_time_home_goals__isnull=False,
                        half_time_away_goals__isnull=False,
                        full_time_home_goals__isnull=False,
                        full_time_away_goals__isnull=False,
                        half_time_home_goals__lte=F("full_time_home_goals"),
                        half_time_away_goals__lte=F("full_time_away_goals"),
                    )
                ),
                name="match_ht_scores_consistent",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if (
            self.season_id
            and self.competition_id
            and self.season.competition_id != self.competition_id
        ):
            errors["season"] = "Season must belong to the match competition."
        if self.home_team_id and self.home_team_id == self.away_team_id:
            errors["away_team"] = "A team cannot play itself."
        if self.kickoff_at and timezone.is_naive(self.kickoff_at):
            errors["kickoff_at"] = "Kickoff datetime must be timezone-aware."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.home_team} vs {self.away_team} "
            f"({self.match_date.isoformat()})"
        )
