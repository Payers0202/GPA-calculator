"""GPA Calculator.

A small Tkinter desktop app that predicts grades from either a grade code
(AA, BA, BB, ...) or a numeric score, using the grading table below, and
computes a weighted GPA. Enter the ECTS value of each course, not its local
credit hours: quality points = ECTS x grade coefficient, and
GPA = sum(quality points) / sum(ECTS). Subjects with 0 ECTS are allowed and do
not affect the GPA. The window uses a burgundy and white palette with a
Light / Dark theme switch in the header.

Run with:
    python gpa_calculator.py

Freeze into a standalone Windows app with PyInstaller (see README.md).
"""

from __future__ import annotations

import csv
import io
import json
import os
import queue
import re
import sys
import threading
import tkinter as tk
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from math import cos, isfinite, radians, sin
from numbers import Real
from tkinter import filedialog, font as tkfont, messagebox, simpledialog, ttk
from typing import Any, Iterable, TypeVar


# ---------------------------------------------------------------------------
# Grading rules and calculation logic (kept separate from the GUI so it can
# be tested without opening a window).
# ---------------------------------------------------------------------------

APP_NAME = "GPA Calculator"
APP_VERSION = "3.11"
APP_AUTHOR = "Papers"
APP_CREDIT = f"Developed by {APP_AUTHOR}"
SESSION_VERSION = 2

MAX_SCORE = 100.0
MAX_CREDITS_PER_SUBJECT = 30.0
MAX_REMAINING_ECTS = 1000.0
# Names may be up to 90 characters so a long catalog label such as
# "CODE - Course name" (the longest bundled one is 81) fits unchanged.
MAX_SUBJECT_NAME_LENGTH = 90
MAX_SEMESTER_NAME_LENGTH = 40
MAX_UNDO_STEPS = 20
DEFAULT_FIRST_SEMESTER_NAME = "1st Semester"
# Optional course list bundled with the app (columns: code, name, ects) and
# used by the Course dropdown in the Add a subject card.
COURSE_CATALOG_SUBDIR = ("assets", "course_catalog.csv")
# Optional course catalog server (catalog_server.py). The app downloads the
# list at launch, caches it next to the session file, and falls back to the
# cached copy and then the bundled CSV whenever the server is unreachable.
CATALOG_URL_ENV = "GPA_CATALOG_URL"
CATALOG_URL_FILENAME = "catalog_url.txt"
CATALOG_CACHE_FILENAME = "courses_cache.json"
DEFAULT_CATALOG_URL = "http://127.0.0.1:8765"
CATALOG_API_PATH = "/api/courses"
CATALOG_TIMEOUT_SECONDS = 4.0
CATALOG_MAX_RESPONSE_BYTES = 4 * 1024 * 1024
CATALOG_POLL_MS = 120

# Plain decimal numbers only: "3.5", "3,5", ".5", "-0" are accepted, while
# "1e2", "inf", "nan" and other float() quirks are rejected.
_NUMBER_RE = re.compile(r"^[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)$")
_SEMESTER_ORDINAL_RE = re.compile(r"^(\d+)(?:st|nd|rd|th) semester$", re.IGNORECASE)


@dataclass(frozen=True)
class GradeBand:
    """One row of the grading table."""

    minimum_score: float
    maximum_score: float
    grade: str
    coefficient: float
    ects_grade: str

    @property
    def score_label(self) -> str:
        if self.minimum_score == 0:
            return "49 & below"
        return f"{int(self.minimum_score)}\u2013{int(self.maximum_score)}"


# Ordered from the highest score band to the lowest. ``minimum_score`` is the
# inclusive lower bound used to look up a score.
GRADE_BANDS: tuple[GradeBand, ...] = (
    GradeBand(90, 100, "AA", 4.0, "A"),
    GradeBand(85, 89, "BA", 3.5, "B*"),
    GradeBand(80, 84, "BB", 3.0, "B*"),
    GradeBand(75, 79, "CB", 2.5, "C*"),
    GradeBand(70, 74, "CC", 2.0, "C*"),
    GradeBand(60, 69, "DC", 1.5, "D"),
    GradeBand(50, 59, "DD", 1.0, "E"),
    GradeBand(0, 49, "FF", 0.0, "F"),
)

# NA ("not assessed") carries no quality points, exactly like FF. It has no
# score range, so it is offered as a grade code without joining GRADE_BANDS
# (the table used to turn a 0-100 score into a grade).
NA_GRADE_BAND = GradeBand(0, 0, "NA", 0.0, "F")
GRADE_OPTIONS: tuple[GradeBand, ...] = (*GRADE_BANDS, NA_GRADE_BAND)
GRADE_CODES: tuple[str, ...] = tuple(band.grade for band in GRADE_OPTIONS)
GRADE_BY_CODE: dict[str, GradeBand] = {
    band.grade: band for band in GRADE_OPTIONS
}
GRADE_HELP = "Type or choose a grade: AA, BA, BB, CB, CC, DC, DD, FF, or NA."


def get_grade_band(grade: str) -> GradeBand:
    """Return the grading-table row for a grade code such as ``"BA"``."""
    code = grade.strip().upper() if isinstance(grade, str) else ""
    band = GRADE_BY_CODE.get(code)
    if band is None:
        raise ValueError(GRADE_HELP)
    return band


class InputError(ValueError):
    """An invalid user input, tied to the field that caused it."""

    def __init__(self, message: str, field: str) -> None:
        super().__init__(message)
        self.field = field


@dataclass(frozen=True)
class Course:
    """A subject with its predicted grade and credit hours.

    ``score`` keeps the numeric score the user typed in "By score" mode (or
    ``None`` when the subject was entered by grade), so the table can show
    both the score and the grade it maps to. The GPA only depends on the
    grade and credits.
    """

    name: str
    grade: str
    credits: float
    score: float | None = None

    def __post_init__(self) -> None:
        # Accept lowercase grades and surrounding spaces, storing "BA" etc.
        band = get_grade_band(self.grade)
        object.__setattr__(self, "grade", band.grade)
        if isinstance(self.credits, bool) or not isinstance(self.credits, Real):
            raise ValueError("Credits must be a number.")
        credits = float(self.credits)
        if not isfinite(credits) or credits < 0:
            raise ValueError("Credits cannot be negative.")
        if credits > MAX_CREDITS_PER_SUBJECT:
            raise ValueError(
                f"Credits cannot exceed {MAX_CREDITS_PER_SUBJECT:g} for one subject."
            )
        if credits == 0:
            credits = 0.0  # normalise "-0" so quality points never show as -0.00
        object.__setattr__(self, "credits", credits)
        if self.score is not None:
            if isinstance(self.score, bool) or not isinstance(self.score, Real):
                raise ValueError("Score must be a number.")
            score = float(self.score)
            if not isfinite(score) or score < 0 or score > MAX_SCORE:
                raise ValueError("Score must be between 0 and 100.")
            object.__setattr__(self, "score", score)

    @property
    def band(self) -> GradeBand:
        return get_grade_band(self.grade)

    @property
    def quality_points(self) -> float:
        """Coefficient multiplied by credit hours (0.0 for a 0-credit subject)."""
        return self.band.coefficient * self.credits

    @property
    def grade_label(self) -> str:
        """Grade shown in the table, e.g. ``BA`` or ``BA \u00b7 88``."""
        if self.score is None:
            return self.grade
        return f"{self.grade} \u00b7 {format_number(self.score, 10)}"


@dataclass(frozen=True)
class GpaResult:
    total_credits: float
    total_quality_points: float
    gpa: float


@dataclass
class Semester:
    """One named semester and its subjects."""

    name: str
    courses: list[Course] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.name = normalise_semester_name(self.name)


def default_semester_name(number: int) -> str:
    """Return "1st Semester", "2nd Semester", ... for a 1-based number."""
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise ValueError("Semester number must be a positive integer.")
    if 10 <= number % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix} Semester"


def next_default_semester_name(existing_names: Iterable[str]) -> str:
    """Pick the next unused 'Nth Semester' name for a new semester.

    Numbering continues after the highest existing "Nth Semester" (so a
    renamed semester is still counted), and is never lower than the number of
    semesters already there (so a renamed first semester is followed by
    "2nd Semester", not "1st Semester" again).
    """
    existing = list(existing_names)
    used = set(existing)
    highest = 0
    numbered = 0
    for name in existing:
        match = _SEMESTER_ORDINAL_RE.match(name.strip())
        if match:
            numbered += 1
            highest = max(highest, int(match.group(1)))
    if numbered:
        number = max(highest + 1, numbered + 1)
    else:
        # Only renamed semesters so far: the new one follows them.
        number = len(existing) + 1
    while default_semester_name(number) in used:
        number += 1
    return default_semester_name(number)


def normalise_semester_name(
    raw: str, fallback: str = DEFAULT_FIRST_SEMESTER_NAME
) -> str:
    """Clean up a semester name, using a fallback when it is left blank."""
    name = " ".join(str(raw).split())
    if not name:
        name = " ".join(str(fallback).split()) or DEFAULT_FIRST_SEMESTER_NAME
    if len(name) > MAX_SEMESTER_NAME_LENGTH:
        raise InputError(
            f"Semester name must be {MAX_SEMESTER_NAME_LENGTH} characters or fewer.",
            "semester_name",
        )
    return name


def grade_for_score(score: float) -> GradeBand:
    """Return the grade band for a predicted score from 0 to 100.

    Scores with decimals between two whole-number bands (for example 89.5)
    are placed in the lower band (BA for 89.5).
    """
    if isinstance(score, bool) or not isinstance(score, Real):
        raise ValueError("Predicted score must be a number.")
    value = float(score)
    if not isfinite(value) or value < 0 or value > MAX_SCORE:
        raise ValueError("Predicted score must be between 0 and 100.")
    for band in GRADE_BANDS:
        if value >= band.minimum_score:
            return band
    raise AssertionError("Score validation and grade bands are out of sync.")


def calculate_gpa(courses: Iterable[Course]) -> GpaResult:
    """Calculate the credit-weighted GPA for one semester.

    Grade mode and score mode both produce a Course, so they can be mixed in
    the same calculation.

    GPA = sum(coefficient x credits) / sum(credits)

    A 0-credit subject contributes 0 quality points and 0 credits, so it does
    not change the GPA (or the totals). At least one subject must carry
    credits, otherwise the GPA is undefined and ValueError is raised.

    The weight of a subject is its ECTS value: GPA = sum(ECTS x coefficient)
    / sum(ECTS). Local weekly credit hours are not ECTS and can give a
    different result, so the ECTS value must be entered, never the local
    credit hours.
    """
    course_list = list(courses)
    if not course_list:
        raise ValueError("Add at least one subject to calculate your GPA.")

    total_credits = sum(course.credits for course in course_list)
    total_quality_points = sum(course.quality_points for course in course_list)
    if total_credits <= 0:
        raise ValueError(
            "At least one subject must have ECTS above 0 to calculate a GPA."
        )

    return GpaResult(
        total_credits=total_credits,
        total_quality_points=total_quality_points,
        gpa=total_quality_points / total_credits,
    )


def _parse_number(raw: str, label: str, field: str) -> float:
    text = str(raw).strip()
    if not text:
        raise InputError(f"{label} is required.", field)
    if not _NUMBER_RE.match(text):
        raise InputError(f"{label} must be a number.", field)
    try:
        # Accept a comma as the decimal separator ("3,5" -> 3.5).
        value = float(text.replace(",", "."))
    except (TypeError, ValueError):
        raise InputError(f"{label} must be a number.", field) from None
    if not isfinite(value):
        raise InputError(f"{label} must be a number.", field)
    return value


def parse_score(raw: str) -> float:
    """Validate a predicted score entered as text."""
    value = _parse_number(raw, "Predicted score", "score")
    if value < 0 or value > MAX_SCORE:
        raise InputError("Predicted score must be between 0 and 100.", "score")
    return value


def parse_grade(raw: str) -> GradeBand:
    """Validate a predicted grade code entered as text."""
    code = str(raw).strip().upper()
    if not code:
        raise InputError("Predicted grade is required.", "grade")
    try:
        return get_grade_band(code)
    except ValueError:
        raise InputError(GRADE_HELP, "grade") from None


def parse_credits(raw: str) -> float:
    """Validate the ECTS value entered as text.

    This is the course's ECTS value, not its local credit hours. 0 is allowed
    for a subject that should not count toward the GPA.
    """
    value = _parse_number(raw, "ECTS value", "credits")
    if value < 0:
        raise InputError("ECTS value cannot be negative.", "credits")
    if value > MAX_CREDITS_PER_SUBJECT:
        raise InputError(
            f"ECTS value cannot exceed {MAX_CREDITS_PER_SUBJECT:g} for one subject.",
            "credits",
        )
    return 0.0 if value == 0 else value


def normalise_subject_name(raw: str, fallback_name: str = "Subject") -> str:
    """Clean up a subject name, using a fallback when it is left blank."""
    name = " ".join(str(raw).split())
    if not name:
        name = " ".join(str(fallback_name).split()) or "Subject"
    if len(name) > MAX_SUBJECT_NAME_LENGTH:
        raise InputError(
            f"Subject name must be {MAX_SUBJECT_NAME_LENGTH} characters or fewer.",
            "name",
        )
    return name


def create_course(
    name: str,
    score_text: str,
    credits_text: str,
    fallback_name: str = "Subject",
) -> Course:
    """Build a Course from a predicted score (0-100) and credit hours."""
    course_name = normalise_subject_name(name, fallback_name)
    score = parse_score(score_text)
    band = grade_for_score(score)
    credits = parse_credits(credits_text)
    return Course(course_name, band.grade, credits, score)


def create_course_from_grade(
    name: str,
    grade_text: str,
    credits_text: str,
    fallback_name: str = "Subject",
) -> Course:
    """Build a Course from a predicted grade code (AA, BA, ...) and credits."""
    course_name = normalise_subject_name(name, fallback_name)
    band = parse_grade(grade_text)
    credits = parse_credits(credits_text)
    return Course(course_name, band.grade, credits)


def next_default_subject_name(existing_names: Iterable[str]) -> str:
    """Return the first unused 'Subject N' name."""
    used = set(existing_names)
    index = 1
    while f"Subject {index}" in used:
        index += 1
    return f"Subject {index}"


def format_number(value: float, decimals: int = 2) -> str:
    """Format a number without unnecessary trailing zeros."""
    text = f"{value:.{decimals}f}".rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


# -- optional course catalog (Course dropdown) --------------------------------


@dataclass(frozen=True)
class CatalogCourse:
    """One entry of the bundled course list: code, name and ECTS value."""

    code: str
    name: str
    ects: float

    @property
    def subject(self) -> str:
        """What the subject name becomes when this course is chosen."""
        return f"{self.code} - {self.name}"

    @property
    def choice(self) -> str:
        """How the course is listed in the dropdown, ECTS included."""
        return f"{self.subject} ({format_number(self.ects, 2)} ECTS)"


def load_course_catalog(path: str | None = None) -> tuple[CatalogCourse, ...]:
    """Load the course list (CSV columns ``code,name,ects``), sorted by code.

    The list is optional: when the file is missing, unreadable or has no
    usable rows an empty catalog is returned, and the app keeps working with
    manually typed subjects. Individual bad rows are skipped.
    """
    if path is None:
        path = resource_path(os.path.join(*COURSE_CATALOG_SUBDIR))
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, UnicodeDecodeError, csv.Error):
        return ()
    catalog: list[CatalogCourse] = []
    seen: set[str] = set()
    for row in rows:
        code = " ".join(str(row.get("code") or "").split()).upper()
        name = " ".join(str(row.get("name") or "").split())
        raw_ects = str(row.get("ects") or "").strip()
        if not code or not name or code in seen:
            continue
        try:
            ects = float(raw_ects)
        except ValueError:
            continue
        if not isfinite(ects) or ects < 0 or ects > MAX_CREDITS_PER_SUBJECT:
            continue
        seen.add(code)
        catalog.append(CatalogCourse(code, name, 0.0 if ects == 0 else ects))
    catalog.sort(key=lambda course: course.code)
    return tuple(catalog)


def course_catalog_matches(
    catalog: Iterable[CatalogCourse], query: str
) -> list[CatalogCourse]:
    """Courses whose code, name or ECTS contains every word typed so far.

    An empty query returns the whole catalog in code order. Matching ignores
    case, punctuation between words ("e-commerce" == "e commerce") and word
    order, so "calc 1", "MTH 101" and "calculus" all find the right courses.
    """
    courses = list(catalog)
    tokens = [
        token
        for token in re.split(r"[\s\-/&,()]+", query.casefold())
        if token and any(char.isalnum() for char in token)
    ]
    if not tokens:
        return courses
    matches = []
    for course in courses:
        haystack = (
            f"{course.code} {course.name} "
            f"{format_number(course.ects, 2)} ects"
        ).casefold()
        if all(_course_token_in(token, haystack) for token in tokens):
            matches.append(course)
    return matches


def _course_token_in(token: str, haystack: str) -> bool:
    """True if ``token`` occurs in ``haystack`` the way the filter expects.

    Plain words match inside longer words, so "mth" finds MTH101 and "calc"
    finds Calculus. Numbers and decimals must stand on their own, though:
    "0 ects" should not also match a 10 ECTS course and "4.5" must not match
    "14.5".
    """
    if not any(char.isdigit() for char in token):
        return token in haystack
    pattern = rf"(?<![0-9.]){re.escape(token)}(?![0-9.])"
    return re.search(pattern, haystack) is not None


def find_catalog_course(
    catalog: Iterable[CatalogCourse], text: str
) -> CatalogCourse | None:
    """Return the course whose code, subject label or dropdown label is ``text``."""
    wanted = " ".join(str(text).split()).casefold()
    if not wanted:
        return None
    for course in catalog:
        if wanted in (
            course.code.casefold(),
            course.subject.casefold(),
            course.choice.casefold(),
        ):
            return course
    return None


# -- course catalog server (download, cache and fallback) --------------------


class CatalogError(Exception):
    """The catalog server could not be reached or sent unusable data."""


@dataclass(frozen=True)
class CatalogSnapshot:
    """A course list downloaded from (or cached for) the catalog server."""

    courses: tuple[CatalogCourse, ...]
    revision: int = 0
    updated_at: str = ""


def resolve_catalog_url(
    catalog_url: str | None, session_path: str | None
) -> str | None:
    """Return the configured catalog server URL, or ``None`` when disabled.

    Priority: an explicit ``catalog_url`` argument, then the
    ``GPA_CATALOG_URL`` environment variable, then a ``catalog_url.txt`` file
    beside the session file, then ``DEFAULT_CATALOG_URL``. The values
    ``off``, ``none``, ``disabled`` and ``0`` disable remote sync; anything
    that is not an http:// or https:// URL is ignored (treated as disabled).
    """
    if catalog_url is not None:
        raw = catalog_url
    else:
        env = os.environ.get(CATALOG_URL_ENV, "").strip()
        if env:
            raw = env
        else:
            raw = ""
            if session_path:
                config_path = os.path.join(
                    os.path.dirname(os.path.abspath(session_path)),
                    CATALOG_URL_FILENAME,
                )
                try:
                    with open(config_path, encoding="utf-8-sig") as handle:
                        raw = handle.read().strip()
                except OSError:
                    raw = ""
            if not raw:
                raw = DEFAULT_CATALOG_URL
    value = str(raw).strip().rstrip("/")
    if not value or value.casefold() in {"off", "none", "disabled", "0"}:
        return None
    lowered = value.casefold()
    if not lowered.startswith(("http://", "https://")):
        return None
    if lowered in {"http:/", "https:/", "http://", "https://"}:
        return None
    return value


def catalog_cache_path(session_path: str) -> str:
    """Where the downloaded course list is cached for this session file."""
    return os.path.join(
        os.path.dirname(os.path.abspath(session_path)), CATALOG_CACHE_FILENAME
    )


def parse_catalog_records(records: Any) -> tuple[CatalogCourse, ...]:
    """Validate course records from the server or cache, sorted by code.

    Individual malformed or duplicate rows are skipped (like the bundled CSV
    loader). Raises :class:`CatalogError` when nothing valid is left, so a
    broken response can never empty the dropdown.
    """
    if not isinstance(records, list):
        raise CatalogError("The server response has no course list.")
    catalog: list[CatalogCourse] = []
    seen: set[str] = set()
    for item in records:
        if not isinstance(item, dict):
            continue
        raw_code = item.get("code")
        raw_name = item.get("name")
        raw_ects = item.get("ects")
        if not isinstance(raw_code, str) or not isinstance(raw_name, str):
            continue
        code = " ".join(raw_code.split()).upper()
        name = " ".join(raw_name.split())
        if not code or not name or code in seen:
            continue
        if len(code) > 24 or len(f"{code} - {name}") > MAX_SUBJECT_NAME_LENGTH:
            continue
        if isinstance(raw_ects, bool) or raw_ects is None:
            continue
        try:
            ects = float(raw_ects)
        except (TypeError, ValueError):
            continue
        if not isfinite(ects) or ects < 0 or ects > MAX_CREDITS_PER_SUBJECT:
            continue
        seen.add(code)
        catalog.append(CatalogCourse(code, name, 0.0 if ects == 0 else ects))
    if not catalog:
        raise CatalogError("The server sent an empty or invalid course list.")
    catalog.sort(key=lambda course: course.code)
    return tuple(catalog)


def catalog_snapshot_from_payload(data: Any) -> CatalogSnapshot:
    """Turn a ``/api/courses`` JSON body (or cached copy) into a snapshot."""
    if not isinstance(data, dict):
        raise CatalogError("The server sent an unexpected response.")
    courses = parse_catalog_records(data.get("courses"))
    raw_revision = data.get("revision", 0)
    revision = (
        raw_revision
        if isinstance(raw_revision, int) and not isinstance(raw_revision, bool)
        else 0
    )
    raw_updated = data.get("updated_at", "")
    updated_at = raw_updated if isinstance(raw_updated, str) else ""
    return CatalogSnapshot(courses, revision, updated_at)


def catalog_snapshot_to_dict(snapshot: CatalogSnapshot) -> dict[str, Any]:
    return {
        "revision": snapshot.revision,
        "updated_at": snapshot.updated_at,
        "courses": [
            {"code": course.code, "name": course.name, "ects": course.ects}
            for course in snapshot.courses
        ],
    }


def fetch_catalog_from_server(
    base_url: str, timeout: float = CATALOG_TIMEOUT_SECONDS
) -> CatalogSnapshot:
    """Download and validate the course list from the catalog server."""
    url = str(base_url).strip().rstrip("/") + CATALOG_API_PATH
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": f"GPA-Calculator/{APP_VERSION}",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(CATALOG_MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise CatalogError(f"The server answered HTTP {exc.code}.") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise CatalogError(f"Could not reach {url}: {reason}") from None
    if len(raw) > CATALOG_MAX_RESPONSE_BYTES:
        raise CatalogError("The server's course list is too large.")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise CatalogError(
            "The server sent a response that is not valid JSON."
        ) from None
    return catalog_snapshot_from_payload(payload)


def load_catalog_cache(path: str) -> CatalogSnapshot | None:
    """Read a cached snapshot; returns ``None`` when missing or corrupt."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    try:
        return catalog_snapshot_from_payload(data)
    except CatalogError:
        return None


def save_catalog_cache(path: str, snapshot: CatalogSnapshot) -> bool:
    """Write the cached snapshot atomically; returns ``True`` on success."""
    temp_path: str | None = None
    try:
        folder = os.path.dirname(os.path.abspath(path))
        if folder:
            os.makedirs(folder, exist_ok=True)
        temp_path = f"{path}.{os.getpid()}.tmp"
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump(
                catalog_snapshot_to_dict(snapshot), handle, ensure_ascii=False
            )
        os.replace(temp_path, path)
        return True
    except OSError:
        if temp_path:
            try:
                os.remove(temp_path)
            except OSError:
                pass
        return False


# -- cumulative GPA (all saved semesters) -------------------------------------


def combine_semester_results(results: Iterable[GpaResult]) -> float | None:
    """Combine any number of semester results into one cumulative GPA.

    CGPA = (sum of all quality points) / (sum of all credits)

    Returns ``None`` when there are no credits at all to divide by.
    """
    total_credits = 0.0
    total_points = 0.0
    for result in results:
        total_credits += result.total_credits
        total_points += result.total_quality_points
    if total_credits <= 0:
        return None
    return total_points / total_credits


# -- target GPA planner -------------------------------------------------------

TARGET_EMPTY = "empty"
TARGET_SECURED = "secured"
TARGET_REACHABLE = "reachable"
TARGET_IMPOSSIBLE = "impossible"
TARGET_ACHIEVED = "achieved"
TARGET_NOT_ENOUGH = "not_enough"


@dataclass(frozen=True)
class TargetPlan:
    """What it takes to reach a target GPA with the ECTS still to be graded."""

    status: str
    target: float
    remaining: float
    current_credits: float
    current_points: float
    total_credits: float
    required: float | None = None
    max_possible: float | None = None
    current_gpa: float | None = None
    gap: float | None = None


def parse_target_gpa(raw: str) -> float:
    """Validate a target GPA entered as text (0 to 4)."""
    value = _parse_number(raw, "Target GPA", "target_gpa")
    if value < 0 or value > 4:
        raise InputError("Target GPA must be between 0 and 4.", "target_gpa")
    return value


def parse_remaining_ects(raw: str) -> float:
    """Validate the ECTS still to be graded (0 or more)."""
    value = _parse_number(raw, "Remaining ECTS", "remaining_ects")
    if value < 0:
        raise InputError("Remaining ECTS cannot be negative.", "remaining_ects")
    if value > MAX_REMAINING_ECTS:
        raise InputError(
            f"Remaining ECTS cannot exceed {MAX_REMAINING_ECTS:g}.",
            "remaining_ects",
        )
    return 0.0 if value == 0 else value


def plan_target_gpa(
    target_gpa: float,
    current_credits: float,
    current_points: float,
    remaining_credits: float = 0.0,
) -> TargetPlan:
    """Work out the average needed in the ECTS that are still to be graded.

    ``current_credits`` / ``current_points`` describe what is already graded
    (one semester, or every semester for a CGPA). ``remaining_credits`` is the
    ECTS still to come. The final average will be
    ``(current_points + needed x remaining) / (current_credits + remaining)``,
    so solving for ``needed`` gives the required average.
    """
    for label, value in (
        ("Target GPA", target_gpa),
        ("Current ECTS", current_credits),
        ("Current quality points", current_points),
        ("Remaining ECTS", remaining_credits),
    ):
        if isinstance(value, bool) or not isinstance(value, Real):
            raise ValueError(f"{label} must be a number.")
        if not isfinite(float(value)):
            raise ValueError(f"{label} must be a finite number.")
    target = float(target_gpa)
    credits = float(current_credits)
    points = float(current_points)
    remaining = float(remaining_credits)
    if target < 0 or target > 4:
        raise ValueError("Target GPA must be between 0 and 4.")
    if credits < 0 or points < 0 or remaining < 0:
        raise ValueError("ECTS and quality points cannot be negative.")
    total = credits + remaining
    if remaining > 0:
        required = (target * total - points) / remaining
        best = (points + 4.0 * remaining) / total
        if required <= 1e-9:
            status = TARGET_SECURED
        elif required > 4.0 + 1e-9:
            status = TARGET_IMPOSSIBLE
        else:
            status = TARGET_REACHABLE
        return TargetPlan(
            status,
            target,
            remaining,
            credits,
            points,
            total,
            required=required,
            max_possible=best,
        )
    if total <= 0:
        return TargetPlan(TARGET_EMPTY, target, remaining, credits, points, total)
    current = points / total
    if current + 1e-9 >= target:
        return TargetPlan(
            TARGET_ACHIEVED,
            target,
            remaining,
            credits,
            points,
            total,
            current_gpa=current,
        )
    return TargetPlan(
        TARGET_NOT_ENOUGH,
        target,
        remaining,
        credits,
        points,
        total,
        current_gpa=current,
        gap=target - current,
    )


def describe_target_plan(plan: TargetPlan) -> str:
    """One plain sentence explaining a target-GPA plan."""
    if plan.status == TARGET_SECURED:
        return (
            f"Target {plan.target:.2f} is already secured \u2014 any grades will do."
        )
    if plan.status == TARGET_REACHABLE:
        assert plan.required is not None
        return (
            f"Need a {plan.required:.2f} average in your remaining "
            f"{format_number(plan.remaining)} ECTS to reach {plan.target:.2f}."
        )
    if plan.status == TARGET_IMPOSSIBLE:
        assert plan.max_possible is not None
        return (
            f"Not reachable in {format_number(plan.remaining)} ECTS \u2014 "
            f"best possible is {plan.max_possible:.2f}."
        )
    if plan.status == TARGET_ACHIEVED:
        assert plan.current_gpa is not None
        return f"Target reached \u2014 your average is {plan.current_gpa:.2f}."
    if plan.status == TARGET_NOT_ENOUGH:
        assert plan.current_gpa is not None and plan.gap is not None
        return (
            f"You are at {plan.current_gpa:.2f}, {plan.gap:.2f} short of "
            f"{plan.target:.2f}. Enter your remaining ECTS."
        )
    return "Add graded ECTS or remaining ECTS to plan."


def target_plan_status_label(plan: TargetPlan) -> str:
    """A short badge for the plan status ("ON TRACK", "OUT OF REACH"...)."""
    if plan.status == TARGET_REACHABLE:
        return "ON TRACK"
    if plan.status == TARGET_SECURED:
        return "SECURED"
    if plan.status == TARGET_IMPOSSIBLE:
        return "OUT OF REACH"
    if plan.status == TARGET_ACHIEVED:
        return "TARGET MET"
    if plan.status == TARGET_NOT_ENOUGH:
        assert plan.gap is not None
        return f"{plan.gap:.2f} SHORT"
    return ""


def target_plan_hero(plan: TargetPlan) -> tuple[str, str]:
    """The big answer for the planner tile and its short caption.

    Reachable plans lead with the average the student needs; the other
    statuses lead with the outcome in plain words.
    """
    if plan.status == TARGET_REACHABLE:
        assert plan.required is not None
        return f"{plan.required:.2f}", "average needed"
    if plan.status == TARGET_SECURED:
        return "Any grades", "you've already secured it"
    if plan.status == TARGET_IMPOSSIBLE:
        assert plan.max_possible is not None
        return "Not reachable", f"best possible is {plan.max_possible:.2f}"
    if plan.status == TARGET_ACHIEVED:
        assert plan.current_gpa is not None
        return "Reached", f"your average is {plan.current_gpa:.2f}"
    if plan.status == TARGET_NOT_ENOUGH:
        assert plan.current_gpa is not None and plan.gap is not None
        return f"{plan.gap:.2f} short", f"your average is {plan.current_gpa:.2f}"
    return "No plan yet", ""


def describe_target_plan_tile(plan: TargetPlan) -> str:
    """One plain sentence under the planner tile's big answer."""
    if plan.status == TARGET_REACHABLE:
        return (
            f"in your remaining {format_number(plan.remaining)} ECTS "
            f"to reach your {plan.target:.2f} target."
        )
    if plan.status == TARGET_SECURED:
        return (
            f"even the lowest grades in your remaining "
            f"{format_number(plan.remaining)} ECTS keep you at "
            f"{plan.target:.2f} or above."
        )
    if plan.status == TARGET_IMPOSSIBLE:
        return (
            f"even straight A's in your remaining "
            f"{format_number(plan.remaining)} ECTS."
        )
    if plan.status == TARGET_ACHIEVED:
        return "You have no ECTS left to grade."
    if plan.status == TARGET_NOT_ENOUGH:
        return "Enter the ECTS you still have to grade to close the gap."
    return TARGET_HINT_EMPTY


# -- summary and CSV export / import -----------------------------------------


def format_summary(courses: Iterable[Course]) -> str:
    """Plain-text summary of the semester for the clipboard."""
    course_list = list(courses)
    lines = ["GPA Calculator - Semester Summary", ""]
    for index, course in enumerate(course_list, 1):
        grade = course.grade
        if course.score is not None:
            grade = f"{course.grade} ({format_number(course.score, 10)}% score)"
        lines.append(
            f"{index}. {course.name} \u2014 {grade} \u2014 "
            f"{format_number(course.credits)} ECTS \u2014 "
            f"{course.quality_points:.2f} quality pts"
        )
    try:
        result = calculate_gpa(course_list)
    except ValueError:
        lines.extend(
            ["", "No GPA yet: add at least one subject with ECTS above 0."]
        )
        return "\n".join(lines)
    lines.extend(
        [
            "",
            f"Total ECTS: {format_number(result.total_credits)}",
            f"Quality points: {result.total_quality_points:.2f}",
            f"Predicted GPA: {result.gpa:.2f} / 4.00",
        ]
    )
    return "\n".join(lines)


CSV_HEADER = (
    "Subject",
    "Grade",
    "Score",
    "Coefficient",
    "ECTS",
    "ECTS Grade",
    "Quality Points",
)
MULTI_CSV_HEADER = ("Semester",) + CSV_HEADER


def courses_to_csv(courses: Iterable[Course]) -> str:
    """CSV text for the course list (with totals and GPA when defined)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    course_list = list(courses)
    for course in course_list:
        writer.writerow(
            (
                course.name,
                course.grade,
                "" if course.score is None else format_number(course.score, 10),
                f"{course.band.coefficient:.1f}",
                format_number(course.credits),
                course.band.ects_grade,
                f"{course.quality_points:.2f}",
            )
        )
    try:
        result = calculate_gpa(course_list)
    except ValueError:
        return buffer.getvalue()
    writer.writerow(())
    writer.writerow(
        ("Total", "", "", "", format_number(result.total_credits), "", f"{result.total_quality_points:.2f}")
    )
    writer.writerow(("GPA", "", "", "", "", "", f"{result.gpa:.2f}"))
    return buffer.getvalue()


def semesters_to_csv(semesters: Iterable[Semester]) -> str:
    """CSV text for every semester, with a leading Semester column.

    A single-semester export has no Semester column, so import can tell the
    two apart: this format always replaces all semesters on import. Empty
    semesters are kept as a marker row and Total / GPA / CGPA footer rows are
    skipped again on import.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(MULTI_CSV_HEADER)
    semester_list = list(semesters)
    all_courses: list[Course] = []
    for semester in semester_list:
        if not semester.courses:
            writer.writerow((semester.name,) + ("",) * (len(MULTI_CSV_HEADER) - 1))
            continue
        for course in semester.courses:
            all_courses.append(course)
            writer.writerow(
                (
                    semester.name,
                    course.name,
                    course.grade,
                    "" if course.score is None else format_number(course.score, 10),
                    f"{course.band.coefficient:.1f}",
                    format_number(course.credits),
                    course.band.ects_grade,
                    f"{course.quality_points:.2f}",
                )
            )
        try:
            result = calculate_gpa(semester.courses)
        except ValueError:
            continue
        writer.writerow(
            (
                semester.name,
                "Total",
                "",
                "",
                "",
                format_number(result.total_credits),
                "",
                f"{result.total_quality_points:.2f}",
            )
        )
        writer.writerow(
            (
                semester.name,
                "GPA",
                "",
                "",
                "",
                "",
                "",
                f"{result.gpa:.2f}",
            )
        )
    if all_courses:
        try:
            combined = calculate_gpa(all_courses)
        except ValueError:
            pass
        else:
            writer.writerow(
                (
                    "",
                    "CGPA",
                    "",
                    "",
                    "",
                    format_number(combined.total_credits),
                    "",
                    f"{combined.gpa:.2f}",
                )
            )
    return buffer.getvalue()


_CSV_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "semester": ("semester", "semester name", "term", "term name"),
    "name": ("subject", "subject name", "course", "course name", "name"),
    "grade": ("grade", "letter grade"),
    "score": ("score", "exam score", "predicted score"),
    "ects": ("ects", "ects value", "ects credits", "credit", "credits"),
}
_CSV_FOOTER_LABELS = {"total", "gpa", "cgpa"}


def _csv_header_key(label: str) -> str:
    """Normalise a CSV header cell so 'Score (%)' and 'score' both match."""
    key = str(label or "").strip().casefold()
    key = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", key)
    key = re.sub(r"[^a-z0-9]+", " ", key)
    return " ".join(key.split())


def _csv_delimiter(text: str) -> str:
    """Guess the list separator from the first non-empty line.

    Comma is the app's own export format; semicolon and tab are what Excel
    uses in locales where the comma is the decimal separator.
    """
    for line in text.splitlines():
        if line.strip():
            counts = {",": line.count(","), ";": line.count(";"), "\t": line.count("\t")}
            best = max(counts, key=lambda mark: counts[mark])
            return best if counts[best] else ","
    return ","


def _csv_table(text: str) -> tuple[Any, dict[str, int]]:
    """Read the header row and map known column names to their positions."""
    source = text.lstrip("\ufeff") if isinstance(text, str) else ""
    reader = csv.reader(io.StringIO(source), delimiter=_csv_delimiter(source))
    header: list[str] | None = None
    for row in reader:
        if any(str(cell).strip() for cell in row):
            header = [str(cell) for cell in row]
            break
    if header is None:
        raise InputError("The CSV file is empty.", "csv")
    columns: dict[str, int] = {}
    for index, label in enumerate(header):
        key = _csv_header_key(label)
        for field_name, aliases in _CSV_COLUMN_ALIASES.items():
            if key in aliases and field_name not in columns:
                columns[field_name] = index
    return reader, columns


def _csv_cell(row: list[str], columns: dict[str, int], field_name: str) -> str:
    index = columns.get(field_name)
    if index is None or index >= len(row):
        return ""
    return str(row[index]).strip()


def _require_csv_columns(columns: dict[str, int]) -> None:
    missing: list[str] = []
    if "name" not in columns:
        missing.append("Subject")
    if "grade" not in columns and "score" not in columns:
        missing.append("Grade or Score")
    if "ects" not in columns:
        missing.append("ECTS")
    if missing:
        raise InputError(
            "The CSV header must include Subject, Grade (or Score) and ECTS. "
            "Missing: " + ", ".join(missing) + ".",
            "csv",
        )


def _csv_course(
    row: list[str], columns: dict[str, int], line: int
) -> Course | None:
    """Parse one subject row; footer rows (Total / GPA / CGPA) return None."""
    raw_name = _csv_cell(row, columns, "name")
    raw_grade = _csv_cell(row, columns, "grade")
    raw_score = _csv_cell(row, columns, "score")
    raw_ects = _csv_cell(row, columns, "ects")
    # The Total and GPA rows at the bottom of an exported file have no
    # grade or score; a real subject called "GPA" with a grade still loads.
    if (
        raw_name.casefold() in _CSV_FOOTER_LABELS
        and not raw_grade
        and not raw_score
    ):
        return None
    if not raw_name:
        raise InputError(f"Row {line} needs a subject name.", "csv")
    try:
        name = normalise_subject_name(raw_name)
        credits = parse_credits(raw_ects)
        if raw_grade:
            band = parse_grade(raw_grade)
            score = parse_score(raw_score) if raw_score else None
            return Course(name, band.grade, credits, score)
        if raw_score:
            score = parse_score(raw_score)
            band = grade_for_score(score)
            return Course(name, band.grade, credits, score)
        raise InputError("A grade or score is required.", "csv")
    except InputError as exc:
        raise InputError(f"Row {line}: {exc}", "csv") from None
    except ValueError as exc:
        raise InputError(f"Row {line}: {exc}", "csv") from None


def courses_from_csv(text: str) -> list[Course]:
    """Read courses back from CSV text (the inverse of :func:`courses_to_csv`).

    A header row is required and must name a subject column, an ECTS column and
    either a grade or a score column (case does not matter, extra columns such
    as Coefficient or Quality Points are ignored and recomputed). An exported
    semester can be imported unchanged: its blank line and Total / GPA footer
    are skipped. Raises :class:`InputError` with a row number for bad data, so
    an import either replaces the semester cleanly or changes nothing.
    """
    reader, columns = _csv_table(text)
    _require_csv_columns(columns)
    courses: list[Course] = []
    for row in reader:
        if not any(str(value).strip() for value in row):
            continue
        course = _csv_course(row, columns, reader.line_num)
        if course is not None:
            courses.append(course)
    if not courses:
        raise InputError("No subjects were found in the CSV file.", "csv")
    return courses


def semesters_from_csv(text: str) -> list[Semester] | None:
    """Read a CSV that has a Semester column, or return None for a single one.

    A file without a Semester column is a normal single-semester export and is
    read with :func:`courses_from_csv`. When the column is present, rows are
    grouped into semesters (in the order they first appear); an empty semester
    is kept as a row with only its name filled in.
    """
    reader, columns = _csv_table(text)
    if "semester" not in columns:
        return None
    _require_csv_columns(columns)
    order: list[str] = []
    groups: dict[str, Semester] = {}
    for row in reader:
        if not any(str(value).strip() for value in row):
            continue
        line = reader.line_num
        raw_name = _csv_cell(row, columns, "name")
        raw_grade = _csv_cell(row, columns, "grade")
        raw_score = _csv_cell(row, columns, "score")
        raw_ects = _csv_cell(row, columns, "ects")
        if (
            raw_name.casefold() in _CSV_FOOTER_LABELS
            and not raw_grade
            and not raw_score
        ):
            continue
        raw_semester = _csv_cell(row, columns, "semester")
        if not raw_semester:
            raise InputError(f"Row {line} needs a semester name.", "csv")
        try:
            semester_name = normalise_semester_name(raw_semester, raw_semester)
        except InputError as exc:
            raise InputError(f"Row {line}: {exc}", "csv") from None
        key = semester_name.casefold()
        empty_marker = not (raw_name or raw_grade or raw_score or raw_ects)
        course: Course | None = None
        if not empty_marker:
            course = _csv_course(row, columns, line)
            if course is None:
                continue
        if key not in groups:
            order.append(key)
            groups[key] = Semester(semester_name)
        if course is not None:
            groups[key].courses.append(course)
    semesters = [groups[key] for key in order]
    if not semesters or not any(semester.courses for semester in semesters):
        raise InputError("No subjects were found in the CSV file.", "csv")
    return semesters


def read_csv_text(path: str) -> str:
    """Read a CSV file saved by the app or Excel (UTF-8, UTF-16 or ANSI).

    Excel on Turkish Windows may save text files in the local code page, so
    UTF-8 (with or without BOM) is tried first, then cp1254 / cp1252.
    """
    with open(path, "rb") as handle:
        raw = handle.read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            raise InputError("The file is not readable text.", "csv") from None
    for encoding in ("utf-8-sig", "cp1254", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise InputError("The file is not readable text.", "csv")


# -- session persistence -----------------------------------------------------


def default_session_path() -> str:
    """Where the last session is stored (per-user application data)."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "GpaCalculator", "session.json")
    return os.path.join(
        os.path.expanduser("~"), ".gpa_calculator", "session.json"
    )


def load_session(path: str) -> dict[str, Any]:
    """Read a saved session; returns an empty dict when missing or invalid."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def session_courses(data: dict[str, Any]) -> list[Course]:
    """Rebuild the saved course list, skipping any corrupt entries."""
    raw_courses = data.get("courses")
    if not isinstance(raw_courses, list):
        return []
    courses: list[Course] = []
    for index, item in enumerate(raw_courses):
        if not isinstance(item, dict):
            continue
        try:
            raw_name = item.get("name")
            name = normalise_subject_name(
                raw_name if isinstance(raw_name, str) else "",
                f"Subject {index + 1}",
            )
            grade = get_grade_band(item.get("grade", "")).grade  # type: ignore[arg-type]
            raw_credits = item.get("credits")
            if isinstance(raw_credits, bool) or not isinstance(
                raw_credits, (int, float)
            ):
                continue
            raw_score = item.get("score")
            if raw_score is not None and (
                isinstance(raw_score, bool) or not isinstance(raw_score, (int, float))
            ):
                raw_score = None
            courses.append(Course(name, grade, float(raw_credits), raw_score))
        except (ValueError, TypeError):
            continue
    return courses


def course_to_session_dict(course: Course) -> dict[str, Any]:
    return {
        "name": course.name,
        "grade": course.grade,
        "credits": course.credits,
        "score": course.score,
    }


def semester_to_session_dict(semester: Semester) -> dict[str, Any]:
    return {
        "name": semester.name,
        "courses": [course_to_session_dict(course) for course in semester.courses],
    }


def session_semesters(data: dict[str, Any]) -> list[Semester]:
    """Rebuild the saved semesters, skipping any corrupt entries.

    Accepts the multi-semester format (``"semesters": [...]``) and the older
    single-semester format (a top-level ``"courses"`` list). Always returns at
    least one semester so the app has somewhere to type.
    """
    semesters: list[Semester] = []
    raw = data.get("semesters")
    if isinstance(raw, list):
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                continue
            fallback = default_semester_name(index + 1)
            raw_name = item.get("name") if isinstance(item.get("name"), str) else ""
            try:
                name = normalise_semester_name(raw_name, fallback)
            except InputError:
                # Overlong name in a hand-edited file: trim it instead of
                # losing the whole semester.
                name = (" ".join(raw_name.split()) or fallback)[
                    :MAX_SEMESTER_NAME_LENGTH
                ].rstrip()
            courses = session_courses({"courses": item.get("courses")})
            semesters.append(Semester(name, courses))
    if not semesters:
        legacy_courses = session_courses(data)
        semesters.append(Semester(DEFAULT_FIRST_SEMESTER_NAME, legacy_courses))
    return semesters


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

FONT_FAMILY = "Segoe UI"
FONT = FONT_FAMILY

APP_EYEBROW = "STUDENT GRADE PLANNER"

MODE_GRADE = "grade"
MODE_SCORE = "score"

THEME_LIGHT = "light"
THEME_DARK = "dark"

PREVIEW_HINT_GRADE = "Type or pick a predicted grade to preview it."
PREVIEW_HINT_SCORE = "Enter a predicted score to preview the grade."
INVALID_PREVIEW_HINT = "Enter a score from 0 to 100 to preview the grade."

HEADER_HEIGHT = 92
DEFAULT_WINDOW_WIDTH = 1240
DEFAULT_WINDOW_HEIGHT = 880
MIN_WINDOW_WIDTH = 1050

# Small, dependency-free animations (GPA count-up, CGPA count-up, GPA meter,
# welcome preview). They run only while the window is visible; when the window
# is withdrawn (tests, scripts) every value is set instantly instead.
ANIMATION_INTERVAL_MS = 16
ANIMATION_DURATION_MS = 300
WELCOME_PREVIEW_GPA = 3.85
WELCOME_ANIMATION_DELAY_MS = 200

# Bottom-right card tabs and editable-text hints.
PLANNER_SCALE = "scale"
PLANNER_TARGET = "target"
ECTS_NOTICE_IMPORTANT = "Important:"
ECTS_NOTICE = "Enter the ECTS value of each course, not its local credit hours."
ECTS_NOTICE_TEXT = f"{ECTS_NOTICE_IMPORTANT} {ECTS_NOTICE}"
CGPA_HINT_NO_SEMESTER = "Start a new semester to see your CGPA."
CGPA_HINT_NO_GRADES = "Add at least one subject with ECTS above 0 to combine."
TARGET_HINT_DEFAULT = "Remaining ECTS = the courses you haven't graded yet."
TARGET_HINT_VALID = "Planned with ECTS values, never local credit hours."
TARGET_HINT_EMPTY = "Add graded ECTS or remaining ECTS to plan."
TARGET_HINT_MISSING_TARGET = "Enter a target GPA from 0.00 to 4.00."
TARGET_TILE_EMPTY = "Type a target GPA and the ECTS you still have to grade."
TARGET_TILE_FIX = "Fix the highlighted box above to see your plan."
TARGET_QUICK_PICKS = ("2.00", "2.50", "3.00", "3.50", "4.00")

# The stick-man assistant at the bottom of the Courses card. The mascot is
# drawn live on a Tk canvas (no image files), and every tip has a stable key
# so a recorded voice clip can be dropped in later as assets/voice/<key>.wav.
ASSISTANT_NAME = "Mr. Papers"
ASSISTANT_POSE_WAVE = "wave"
ASSISTANT_POSE_TIP = "tip"
ASSISTANT_POSE_THUMBS = "thumbs"
ASSISTANT_POSE_THINK = "think"
ASSISTANT_POSE_SMUG = "smug"  # raised eyebrow, smirk and a little flame: GPA roasts
ASSISTANT_POSE_CROSS = "cross"  # arms crossed and frowning, for the secret spot
ASSISTANT_CANVAS_HEIGHT = 136  # 96-DPI pixels; scaled with the window
ASSISTANT_MASCOT_HEIGHT = 114
ASSISTANT_TIP_PREFIX = "Tip:"
ASSISTANT_VOICE_SUBDIR = ("assets", "voice")
ASSISTANT_VOICE_DELAY_MS = 350
# A small hidden spot on the mascot (his hip / crotch area, in the same local
# 210 x 240 units as the drawing). Poking it there is not appreciated: each
# poke cycles through ASSISTANT_PRIVATE_KEYS, and after the last warning the
# app closes itself once that clip has had time to finish.
ASSISTANT_PRIVATE_SPOT = (82.0, 148.0, 118.0, 192.0)
ASSISTANT_PRIVATE_KEYS = ("stop", "warning_1", "warning_2", "warning_3")
ASSISTANT_GOODBYE_DELAY_MS = 4000  # fallback when there is no warning_3 clip
ASSISTANT_GOODBYE_GRACE_MS = 500  # pause after the clip's last sound
ASSISTANT_GOODBYE_MIN_MS = 2500
ASSISTANT_GOODBYE_MAX_MS = 20000

# GPA verdicts: whenever one of these reactions comes with a changed semester
# GPA or CGPA, Mr. Papers roasts or compliments it instead of showing the
# neutral reaction. The first subject and imports into an empty semester keep
# their welcoming lines; the next change starts the verdicts.
ASSISTANT_VERDICT_EVENTS = frozenset(
    {
        "added",
        "added_from_list",
        "code_added",
        "updated",
        "ects_edited",
        "ects_fixed",
        "removed",
        "removed_multiple",
        "undo",
        "imported",
    }
)
# (lowest value, key suffix, kind). Checked from the top down.
ASSISTANT_VERDICT_BANDS: tuple[tuple[float, str, str], ...] = (
    (3.50, "elite", "compliment"),
    (3.00, "good", "compliment"),
    (2.50, "mid", "roast"),
    (2.00, "warn", "roast"),
    (0.00, "danger", "roast"),
)
# Dynamic verdict templates: {metric} is "GPA" or "CGPA" and {value} is the
# value with two decimals. Each band rotates through its lines, so asking
# again gets a fresh roast or compliment.
ASSISTANT_VERDICT_TEMPLATES: dict[str, tuple[str, ...]] = {
    "elite": (
        "{metric} {value}? Save some A's for the rest of us, professor's pet.",
        "Look at that {metric}: {value}. Frame it before the curve gets jealous.",
        "{metric} {value}! Are you secretly grading the professors? Respect.",
    ),
    "good": (
        "{metric} {value} - solid work! The dean's list is within sniffing distance.",
        "{metric} {value}! Not quite legendary, but definitely group-chat brag worthy.",
        "{metric} {value}. You're making the curve look bad. Keep going!",
    ),
    "mid": (
        "{metric} {value}? Ah, the classic 'I'll do better next semester' origin story.",
        "{metric} {value}. Perfectly average: the participation trophy of GPAs.",
        "{metric} {value}. Not bad, not great. Welcome to Club Mid, population: you.",
    ),
    "warn": (
        "{metric} {value}? That's not a GPA, that's a cry for help from your transcript.",
        "{metric} {value}. Your GPA is doing a handstand, and not the impressive kind.",
        "{metric} {value}. Have you considered making 'studying' your whole personality?",
    ),
    "danger": (
        "{metric} {value}? Bold. I'd roast harder, but your transcript already did.",
        "{metric} {value}. This GPA is a fixer-upper with excellent demolition potential.",
        "{metric} {value}? Good news: nowhere to go but up! Bad news: that's a long way up.",
    ),
}


@dataclass(frozen=True)
class AssistantTip:
    """One thing the stick-man can say, with the pose he strikes saying it."""

    key: str
    pose: str
    text: str


ASSISTANT_TIPS: dict[str, AssistantTip] = {
    # Contextual tips: chosen from what is currently on screen.
    "greeting": AssistantTip(
        "greeting",
        ASSISTANT_POSE_WAVE,
        f"Hi, I'm {ASSISTANT_NAME}, your GPA assistant. Add your first subject and I'll start judging... I mean helping.",
    ),
    "ects": AssistantTip(
        "ects",
        ASSISTANT_POSE_TIP,
        "Tip: Enter ECTS, not local credit hours. They look similar, but only one of them is grading you.",
    ),
    "zero_ects": AssistantTip(
        "zero_ects",
        ASSISTANT_POSE_THINK,
        "0 ECTS? Bold. That subject won't touch your GPA, so fix the ECTS if it deserves credit.",
    ),
    "catalog_pick": AssistantTip(
        "catalog_pick",
        ASSISTANT_POSE_TIP,
        "Tip: ECTS comes from the course list. If it's wrong for your course, type the right value before it ruins your average.",
    ),
    "score_mode": AssistantTip(
        "score_mode",
        ASSISTANT_POSE_TIP,
        "Score mode! Give me a number out of 100 and I'll do the grade math for you. I'm helpful like that.",
    ),
    "grade_mode": AssistantTip(
        "grade_mode",
        ASSISTANT_POSE_TIP,
        "Grade mode! Pick a letter grade, or switch to score and let me convert a number out of 100.",
    ),
    "cgpa": AssistantTip(
        "cgpa",
        ASSISTANT_POSE_THUMBS,
        "Your CGPA combines every saved semester. Think of it as your greatest hits album, with fewer encores.",
    ),
    "edit_hint": AssistantTip(
        "edit_hint",
        ASSISTANT_POSE_TIP,
        "Tip: Double-click a subject to edit it, or press Ctrl+Z to undo. I'm judging you gently.",
    ),
    "target_tab": AssistantTip(
        "target_tab",
        ASSISTANT_POSE_TIP,
        "Type a target GPA and remaining ECTS. I'll tell you what average you need, no crystal ball required.",
    ),
    "target_reachable": AssistantTip(
        "target_reachable",
        ASSISTANT_POSE_THUMBS,
        "You're on track for your target GPA. Keep it up! I might even stop roasting you.",
    ),
    "target_secured": AssistantTip(
        "target_secured",
        ASSISTANT_POSE_THUMBS,
        "Target secured! Any grades in the remaining ECTS will do. Even nap-level grades.",
    ),
    "target_achieved": AssistantTip(
        "target_achieved",
        ASSISTANT_POSE_THUMBS,
        "Target achieved! Your average already meets your goal. Overachiever alert - I respect it.",
    ),
    "target_impossible": AssistantTip(
        "target_impossible",
        ASSISTANT_POSE_THINK,
        "That target is out of reach. Lower the target GPA, add remaining ECTS, or discover a time machine.",
    ),
    "target_not_enough": AssistantTip(
        "target_not_enough",
        ASSISTANT_POSE_THINK,
        "You're a little short of that target. Enter your remaining ECTS so I can plan the heist.",
    ),
    "target_empty": AssistantTip(
        "target_empty",
        ASSISTANT_POSE_THINK,
        "Add graded ECTS or remaining ECTS and I'll plan your target GPA. I have a spreadsheet and zero shame.",
    ),
    # Reaction tips: shown right after the user does something.
    "welcome_done": AssistantTip(
        "welcome_done",
        ASSISTANT_POSE_WAVE,
        f"Ready when you are! I'm {ASSISTANT_NAME}. Add your first subject and let's see what kind of GPA we're dealing with.",
    ),
    "first_subject": AssistantTip(
        "first_subject",
        ASSISTANT_POSE_THUMBS,
        "First subject added! Your GPA now updates after every change. The pressure starts... now.",
    ),
    "added_from_list": AssistantTip(
        "added_from_list",
        ASSISTANT_POSE_THUMBS,
        "Added from the course list! Double-click the subject if its ECTS needs changing. I won't tell the registrar.",
    ),
    "added": AssistantTip(
        "added",
        ASSISTANT_POSE_THUMBS,
        "Added! Watch your GPA and CGPA update live. It's like reality TV, but with numbers.",
    ),
    "code_added": AssistantTip(
        "code_added",
        ASSISTANT_POSE_THUMBS,
        "Found it by code! If the ECTS is wrong, double-click the subject and change it.",
    ),
    "updated": AssistantTip(
        "updated",
        ASSISTANT_POSE_THUMBS,
        "Updated! Your GPA has been recalculated. Drumroll, please...",
    ),
    "ects_edited": AssistantTip(
        "ects_edited",
        ASSISTANT_POSE_THUMBS,
        "ECTS updated! Your GPA now uses the new value. The plot thickens.",
    ),
    "ects_fixed": AssistantTip(
        "ects_fixed",
        ASSISTANT_POSE_THUMBS,
        "Fixed! That subject now counts toward your GPA. Look at you, doing admin.",
    ),
    "editing": AssistantTip(
        "editing",
        ASSISTANT_POSE_TIP,
        "Edit the fields above, then press Save changes. Press Esc to cancel. No pressure.",
    ),
    "edit_cancelled": AssistantTip(
        "edit_cancelled",
        ASSISTANT_POSE_TIP,
        "Edit cancelled. Nothing was changed. Your GPA lives to see another day.",
    ),
    "add_error": AssistantTip(
        "add_error",
        ASSISTANT_POSE_THINK,
        "Let's fix that field, then press Add subject again. I'll wait. I'm very patient for a stick figure.",
    ),
    "ects_error": AssistantTip(
        "ects_error",
        ASSISTANT_POSE_THINK,
        "That ECTS value doesn't look right. Type a number like 3, 4.5 or 6, then press Add subject.",
    ),
    "removed": AssistantTip(
        "removed",
        ASSISTANT_POSE_TIP,
        "Subject removed. Press Ctrl+Z to undo if that was a mistake. I wasn't counting anyway.",
    ),
    "removed_multiple": AssistantTip(
        "removed_multiple",
        ASSISTANT_POSE_TIP,
        "Subjects removed. Press Ctrl+Z to undo if that was a mistake. They were getting crowded.",
    ),
    "removed_last": AssistantTip(
        "removed_last",
        ASSISTANT_POSE_WAVE,
        "That was the last subject. Add a new one whenever you're ready; I'll keep the roast warm.",
    ),
    "cleared": AssistantTip(
        "cleared",
        ASSISTANT_POSE_TIP,
        "All subjects cleared. Press Ctrl+Z to restore them. My roast senses are tingling.",
    ),
    "clear_cancelled": AssistantTip(
        "clear_cancelled",
        ASSISTANT_POSE_THUMBS,
        "Phew! Nothing was cleared. Crisis averted, GPA intact.",
    ),
    "undo": AssistantTip(
        "undo",
        ASSISTANT_POSE_THUMBS,
        "Last change restored. Nice and safe. I'm pretending I wasn't worried.",
    ),
    "undo_empty": AssistantTip(
        "undo_empty",
        ASSISTANT_POSE_THINK,
        "Nothing to undo yet. Remove or edit something first, then try me.",
    ),
    "new_semester": AssistantTip(
        "new_semester",
        ASSISTANT_POSE_WAVE,
        "New semester started! Earlier semesters still count toward your CGPA. No pressure, fresh meat.",
    ),
    "semester_renamed": AssistantTip(
        "semester_renamed",
        ASSISTANT_POSE_WAVE,
        "Semester renamed! All its subjects are saved under the new name. Fancy.",
    ),
    "semester_deleted": AssistantTip(
        "semester_deleted",
        ASSISTANT_POSE_TIP,
        "Semester deleted. The remaining semesters still count toward your CGPA. Moving on!",
    ),
    "semester_delete_cancelled": AssistantTip(
        "semester_delete_cancelled",
        ASSISTANT_POSE_THUMBS,
        "Good call! Nothing was deleted. I'd hug you, but I'm mostly lines.",
    ),
    "copied": AssistantTip(
        "copied",
        ASSISTANT_POSE_THUMBS,
        "Summary copied! Paste it wherever you keep your notes. Look at you, organised.",
    ),
    "copy_empty": AssistantTip(
        "copy_empty",
        ASSISTANT_POSE_THINK,
        "Add a subject first, then I'll copy your summary. I can't roast an empty list.",
    ),
    "exported": AssistantTip(
        "exported",
        ASSISTANT_POSE_THUMBS,
        "CSV exported! Open it in Excel or Google Sheets and admire your survival data.",
    ),
    "export_empty": AssistantTip(
        "export_empty",
        ASSISTANT_POSE_THINK,
        "Add a subject first, then I'll export your grades as a CSV. I believe in you. Mostly.",
    ),
    "imported": AssistantTip(
        "imported",
        ASSISTANT_POSE_THUMBS,
        "CSV imported! Check each subject's ECTS before you plan ahead. Trust, but verify.",
    ),
    "import_error": AssistantTip(
        "import_error",
        ASSISTANT_POSE_THINK,
        "I couldn't read that CSV. It needs Subject, Grade, Score and ECTS columns. Nice try, though.",
    ),
    "verdict_empty": AssistantTip(
        "verdict_empty",
        ASSISTANT_POSE_SMUG,
        "No grades yet? I can't roast an empty GPA. Add a subject and give me something to work with.",
    ),
    # Verdict bands: the live text fills {metric} (GPA or CGPA) and {value}
    # in, and rotates through the three lines in ASSISTANT_VERDICT_TEMPLATES.
    # The entries here hold the first template so docs and voice clips have
    # one stable key per band.
    "verdict_elite": AssistantTip(
        "verdict_elite",
        ASSISTANT_POSE_THUMBS,
        ASSISTANT_VERDICT_TEMPLATES["elite"][0],
    ),
    "verdict_good": AssistantTip(
        "verdict_good",
        ASSISTANT_POSE_THUMBS,
        ASSISTANT_VERDICT_TEMPLATES["good"][0],
    ),
    "verdict_mid": AssistantTip(
        "verdict_mid",
        ASSISTANT_POSE_SMUG,
        ASSISTANT_VERDICT_TEMPLATES["mid"][0],
    ),
    "verdict_warn": AssistantTip(
        "verdict_warn",
        ASSISTANT_POSE_SMUG,
        ASSISTANT_VERDICT_TEMPLATES["warn"][0],
    ),
    "verdict_danger": AssistantTip(
        "verdict_danger",
        ASSISTANT_POSE_SMUG,
        ASSISTANT_VERDICT_TEMPLATES["danger"][0],
    ),
    # Secret-spot reactions: only shown when someone keeps poking the mascot's
    # hidden spot. The last one is followed by closing the app.
    "stop": AssistantTip(
        "stop",
        ASSISTANT_POSE_CROSS,
        "Stop! That's not a button. Click me somewhere else, you absolute menace.",
    ),
    "warning_1": AssistantTip(
        "warning_1",
        ASSISTANT_POSE_CROSS,
        "Warning one of three: I said stop! Keep poking me and you'll be sorry.",
    ),
    "warning_2": AssistantTip(
        "warning_2",
        ASSISTANT_POSE_CROSS,
        "Warning two of three: Last chance! One more click and I'll close the app.",
    ),
    "warning_3": AssistantTip(
        "warning_3",
        ASSISTANT_POSE_CROSS,
        "Warning three of three: That's it! Closing the app now. Goodbye. Remember my roast.",
    ),
}

# Clicking the assistant cycles through these general tips; "verdict" is
# resolved live into a GPA / CGPA roast or compliment.
ASSISTANT_TOUR = ("ects", "edit_hint", "cgpa", "greeting", "verdict")


def assistant_verdict_band(value: float) -> str:
    """Which verdict a GPA / CGPA value earns (elite, good, mid, warn, danger)."""
    for threshold, band, _kind in ASSISTANT_VERDICT_BANDS:
        if value >= threshold:
            return band
    return ASSISTANT_VERDICT_BANDS[-1][1]


def assistant_verdict_is_compliment(band: str) -> bool:
    """True for compliment bands, False for roast bands."""
    for _threshold, name, kind in ASSISTANT_VERDICT_BANDS:
        if name == band:
            return kind == "compliment"
    return False


def assistant_verdict(
    value: float, metric: str = "GPA", step: int = 0
) -> tuple[str, str, str]:
    """Build a dynamic verdict: ``(tip_key, pose, text)`` for a GPA/CGPA value.

    ``step`` rotates through the band's lines so each request gets a fresh
    roast or compliment. Compliments use the thumbs-up pose (and key
    ``verdict_elite`` / ``verdict_good``); roasts use the smug pose with the
    little flame (``verdict_mid`` / ``verdict_warn`` / ``verdict_danger``).
    """
    band = assistant_verdict_band(value)
    templates = ASSISTANT_VERDICT_TEMPLATES[band]
    label = "CGPA" if str(metric).strip().upper() == "CGPA" else "GPA"
    text = templates[step % len(templates)].format(
        metric=label, value=f"{value:.2f}"
    )
    pose = (
        ASSISTANT_POSE_THUMBS
        if assistant_verdict_is_compliment(band)
        else ASSISTANT_POSE_SMUG
    )
    return f"verdict_{band}", pose, text


def assistant_voice_path(key: str) -> str:
    """Where the optional recorded clip for a tip lives (assets/voice/<key>.wav)."""
    return resource_path(os.path.join(*ASSISTANT_VOICE_SUBDIR, f"{key}.wav"))


def rounded_rect_points(
    x1: float, y1: float, x2: float, y2: float, radius: float, steps: int = 5
) -> list[float]:
    """Clockwise points around a rounded rectangle for a smooth canvas polygon."""
    r = max(0.0, min(radius, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    corners = (
        (x2 - r, y1 + r, -90.0),  # top-right
        (x2 - r, y2 - r, 0.0),  # bottom-right
        (x1 + r, y2 - r, 90.0),  # bottom-left
        (x1 + r, y1 + r, 180.0),  # top-left
    )
    points: list[float] = []
    for cx, cy, start in corners:
        for step in range(steps + 1):
            angle = radians(start + 90.0 * step / steps)
            points.extend((cx + r * cos(angle), cy + r * sin(angle)))
    return points


@dataclass(frozen=True)
class Theme:
    """Every colour the window uses, for one appearance (light or dark)."""

    name: str
    # Page and cards
    bg: str
    card: str
    ink: str
    muted: str
    border: str
    # Burgundy accent (buttons, selected controls, preview text)
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_disabled: str
    accent_disabled_fg: str
    accent_text: str
    accent_soft: str
    selection_bg: str
    # Header bar
    header_bg: str
    header_fg: str
    header_muted: str
    header_seg_bg: str
    header_seg_pressed: str
    header_seg_active_bg: str
    header_seg_active_fg: str
    header_seg_fg: str
    badge_bg: str
    badge_fg: str
    # Result panel
    result_bg: str
    result_fg: str
    result_muted: str
    result_divider: str
    result_track: str
    result_bar: str
    # Buttons inside the result panel (Copy summary / Export CSV)
    result_button_bg: str
    result_button_hover: str
    result_button_pressed: str
    result_button_fg: str
    # Inputs and segmented "By grade / By score" control
    field_bg: str
    field_focus_bg: str
    mode_bg: str
    mode_active_bg: str
    mode_pressed_bg: str
    # Secondary and danger buttons
    secondary_bg: str
    secondary_hover: str
    secondary_pressed: str
    secondary_disabled_bg: str
    secondary_fg: str
    secondary_disabled_fg: str
    danger_bg: str
    danger_hover: str
    danger_pressed: str
    danger_disabled_bg: str
    danger_fg: str
    danger_disabled_fg: str
    danger_text: str
    # Tables and scrollbars
    tree_bg: str
    tree_field_bg: str
    tree_fg: str
    heading_bg: str
    heading_active_bg: str
    heading_fg: str
    scrollbar_bg: str
    scrollbar_trough: str
    scrollbar_arrow: str


# Light look: burgundy (#8E1B3A) on white, with rose tints.
LIGHT_THEME = Theme(
    name=THEME_LIGHT,
    bg="#F6F0F2",
    card="#FFFFFF",
    ink="#2A161D",
    muted="#75626B",
    border="#E4D5DA",
    accent="#8E1B3A",
    accent_hover="#771531",
    accent_pressed="#5F1027",
    accent_disabled="#D8A9B7",
    accent_disabled_fg="#FDF4F7",
    accent_text="#8E1B3A",
    accent_soft="#F5DEE5",
    selection_bg="#F0D0DA",
    header_bg="#8E1B3A",
    header_fg="#FFFFFF",
    header_muted="#F2CDD8",
    header_seg_bg="#7A1530",
    header_seg_pressed="#641026",
    header_seg_active_bg="#FFFFFF",
    header_seg_active_fg="#7A1530",
    header_seg_fg="#F4D6DE",
    badge_bg="#F7E4EA",
    badge_fg="#7A1530",
    result_bg="#5E1025",
    result_fg="#FFFFFF",
    result_muted="#EDC3CE",
    result_divider="#8A2A44",
    result_track="#7A2440",
    result_bar="#F2C14E",
    result_button_bg="#7A1F3A",
    result_button_hover="#8F2847",
    result_button_pressed="#4A0C1D",
    result_button_fg="#FFFFFF",
    field_bg="#FBF7F8",
    field_focus_bg="#FFFFFF",
    mode_bg="#F3E8EB",
    mode_active_bg="#EAD9DE",
    mode_pressed_bg="#E0CBD2",
    secondary_bg="#F3E8EB",
    secondary_hover="#EAD9DE",
    secondary_pressed="#E0CBD2",
    secondary_disabled_bg="#F8F3F4",
    secondary_fg="#2A161D",
    secondary_disabled_fg="#B5A5AC",
    danger_bg="#FCEBE9",
    danger_hover="#F7D6D2",
    danger_pressed="#F0BDB7",
    danger_disabled_bg="#F9F4F4",
    danger_fg="#9B1C1C",
    danger_disabled_fg="#C2B0B0",
    danger_text="#B42318",
    tree_bg="#FFFFFF",
    tree_field_bg="#FFFFFF",
    tree_fg="#2A161D",
    heading_bg="#F7EDF0",
    heading_active_bg="#EFE0E5",
    heading_fg="#5E1025",
    scrollbar_bg="#D9C4CB",
    scrollbar_trough="#FFFFFF",
    scrollbar_arrow="#8A6B76",
)

# Night mode: near-black plum surfaces with the burgundy lifted so it stays
# readable, and soft rose for preview text.
DARK_THEME = Theme(
    name=THEME_DARK,
    bg="#141013",
    card="#1F1820",
    ink="#F6ECEF",
    muted="#B7A3AC",
    border="#3A2B33",
    accent="#BE3455",
    accent_hover="#D64B6B",
    accent_pressed="#9E2745",
    accent_disabled="#5C2B3A",
    accent_disabled_fg="#D8BFC8",
    accent_text="#F58FA6",
    accent_soft="#47202D",
    selection_bg="#572639",
    header_bg="#6E1430",
    header_fg="#FFFFFF",
    header_muted="#F0C6D3",
    header_seg_bg="#581026",
    header_seg_pressed="#460C1D",
    header_seg_active_bg="#FFFFFF",
    header_seg_active_fg="#6E1430",
    header_seg_fg="#F0C6D3",
    badge_bg="#F5DFE6",
    badge_fg="#6E1430",
    result_bg="#32101E",
    result_fg="#FFFFFF",
    result_muted="#DDB4C1",
    result_divider="#5A2739",
    result_track="#4C2132",
    result_bar="#F2B95F",
    result_button_bg="#4A1B2F",
    result_button_hover="#5F2740",
    result_button_pressed="#2A0D19",
    result_button_fg="#FFFFFF",
    field_bg="#2A2029",
    field_focus_bg="#33272F",
    mode_bg="#2A2029",
    mode_active_bg="#3A2C35",
    mode_pressed_bg="#463540",
    secondary_bg="#33262F",
    secondary_hover="#40303A",
    secondary_pressed="#281D25",
    secondary_disabled_bg="#241D23",
    secondary_fg="#F6ECEF",
    secondary_disabled_fg="#75636D",
    danger_bg="#4A1F24",
    danger_hover="#5D282E",
    danger_pressed="#3A171B",
    danger_disabled_bg="#271D21",
    danger_fg="#FFB4AB",
    danger_disabled_fg="#7E666E",
    danger_text="#FF9D93",
    tree_bg="#1F1820",
    tree_field_bg="#1F1820",
    tree_fg="#F6ECEF",
    heading_bg="#2B2029",
    heading_active_bg="#3A2B36",
    heading_fg="#F0D5DD",
    scrollbar_bg="#4B3742",
    scrollbar_trough="#1F1820",
    scrollbar_arrow="#B7A3AC",
)

THEMES: dict[str, Theme] = {
    THEME_LIGHT: LIGHT_THEME,
    THEME_DARK: DARK_THEME,
}


def resource_path(relative_path: str) -> str:
    """Find a bundled file both when run from source and from a frozen exe."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative_path)


_GEOMETRY_RE = re.compile(r"^(\d+)x(\d+)([+-]\d+)([+-]\d+)$")


def _enable_dpi_awareness() -> None:
    """Ask Windows to render the window at native resolution (crisp fonts)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()  # type: ignore[attr-defined]
    except Exception:
        # DPI awareness is a nice-to-have; never let it stop the app starting.
        pass


T = TypeVar("T", bound=tk.Misc)


class _Tooltip:
    """A small delayed hint shown under a compact control on hover."""

    DELAY_MS = 500

    def __init__(self, widget: tk.Misc, app: "GpaCalculatorApp", text: str) -> None:
        self.widget = widget
        self.app = app
        self.text = text
        self._job: str | None = None
        self._window: tk.Toplevel | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._on_destroy, add="+")

    def _cancel(self) -> None:
        if self._job is not None:
            try:
                self.widget.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _schedule(self, _event: object | None = None) -> None:
        self._cancel()
        try:
            self._job = self.widget.after(self.DELAY_MS, self._show)
        except tk.TclError:
            self._job = None

    def _show(self) -> None:
        self._job = None
        if self._window is not None:
            return
        try:
            if not self.widget.winfo_viewable():
                return
        except tk.TclError:
            return
        theme = self.app.theme
        try:
            window = tk.Toplevel(self.widget)
            window.wm_overrideredirect(True)
            window.attributes("-topmost", True)
            padding_x, padding_y, gap = self.app.px(7), self.app.px(3), self.app.px(6)
            tk.Label(
                window,
                text=self.text,
                bg=theme.ink,
                fg=theme.card,
                font=(FONT, 8),
                padx=padding_x,
                pady=padding_y,
                bd=0,
            ).pack()
            window.update_idletasks()
            x = self.widget.winfo_rootx() + self.widget.winfo_width() // 2
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + gap
            x = max(0, x - window.winfo_reqwidth() // 2)
            window.geometry(f"+{x}+{y}")
            self._window = window
        except tk.TclError:
            self._window = None

    def _hide(self, _event: object | None = None) -> None:
        self._cancel()
        self._destroy_window()

    def _destroy_window(self) -> None:
        if self._window is not None:
            try:
                self._window.destroy()
            except tk.TclError:
                pass
            self._window = None

    def _on_destroy(self, _event: object | None = None) -> None:
        self._cancel()
        self._destroy_window()


class GpaCalculatorApp(tk.Tk):
    """The main application window.

    ``session_path`` enables remembering the courses, theme, window geometry
    and target-GPA planner fields between launches (``main()`` passes the
    user's default path; tests and scripts can leave it as ``None`` to opt
    out).
    """

    def __init__(
        self,
        theme: str | None = None,
        session_path: str | None = None,
        catalog_url: str | None = None,
    ) -> None:
        _enable_dpi_awareness()
        self._session_path = session_path
        self._session_data: dict[str, Any] = (
            load_session(session_path) if session_path else {}
        )
        self._catalog_url = resolve_catalog_url(catalog_url, session_path)
        self._catalog_cache_path = (
            catalog_cache_path(session_path) if session_path else None
        )
        self._closing = False
        super().__init__()
        # On high-DPI displays every pixel measurement is scaled by this
        # factor; fonts already scale themselves because they are in points.
        self.scale_factor = max(1.0, min(3.0, self.winfo_fpixels("1i") / 96.0))

        if theme is None:
            remembered = self._session_data.get("theme")
            theme = remembered if isinstance(remembered, str) else THEME_LIGHT
        self.theme_name = theme if theme in THEMES else THEME_LIGHT
        self.theme = THEMES[self.theme_name]
        # Widgets grouped by colour role, repainted whenever the theme changes.
        self._themed_widgets: dict[str, list[tk.Misc]] = {}

        # All semesters live in ``self.semesters``; ``self.courses`` is always
        # the active semester's course list (the same list object, so every
        # existing add/remove/undo operation edits the right semester).
        self.semesters: list[Semester] = [Semester(DEFAULT_FIRST_SEMESTER_NAME)]
        self.active_semester_index = 0
        self.courses: list[Course] = self.semesters[0].courses
        self._editing_index: int | None = None
        # Each entry is (description, removed items, optional course snapshot,
        # optional all-semesters snapshot, active semester index). Normal
        # removes / edits restore "items" in place; a CSV import stores a
        # snapshot so Undo can replace the imported data.
        self._undo_stack: list[
            tuple[
                str,
                list[tuple[int, Course]],
                list[Course] | None,
                list[Semester] | None,
                int,
            ]
        ] = []
        self._feedback_is_error = False
        self._feedback_kind = "hint"
        self._cumulative_value: float | None = None
        # Assistant state: the active plan (only while the Target GPA tab is
        # open), the tip currently shown and any pending voice clip.
        self._assistant_plan: TargetPlan | None = None
        self._assistant_override: str | None = None
        self._assistant_spoken_key: str | None = None
        self._assistant_voice_pending: str | None = None
        self._assistant_enabled = True
        self._assistant_verdict_step = 0
        self._assistant_import_from_empty = False
        # Secret-spot pokes so far, the pending self-close job, and where the
        # mascot was last drawn (ox, oy, pixels per local unit) for hit tests.
        self._assistant_private_step = 0
        self._assistant_close_job: str | None = None
        self._assistant_geometry: tuple[float, float, float] | None = None
        self._welcome_visible = False
        # Scripts and tests that do not pass a session path never see the
        # first-run welcome screen; the real app shows it until dismissed.
        self._onboarded = session_path is None

        # Animation state: pending ``after`` jobs and the number each animated
        # label currently shows. Kept per label so a new value tweens smoothly
        # from wherever the previous animation got to.
        self._anim_jobs: dict[str, str] = {}
        self._anim_values: dict[str, float] = {}
        self._anim_targets: dict[str, float] = {}
        self._gpa_meter_fraction = 0.0
        self._tooltips: list[_Tooltip] = []
        # Course list: the last snapshot downloaded from the catalog server
        # (when one is cached beside the session file), otherwise the bundled
        # CSV. The network refresh runs separately via
        # refresh_course_catalog_async() so tests and scripts stay offline.
        cached_catalog = (
            load_catalog_cache(self._catalog_cache_path)
            if self._catalog_cache_path
            else None
        )
        if cached_catalog is not None:
            self.course_catalog = cached_catalog.courses
            self._catalog_revision = cached_catalog.revision
            self._catalog_updated_at = cached_catalog.updated_at
            self._catalog_source = "cache"
        else:
            self.course_catalog = load_course_catalog()
            self._catalog_revision = 0
            self._catalog_updated_at = ""
            self._catalog_source = "bundled"
        self._catalog_queue: queue.Queue[
            tuple[str, CatalogSnapshot | None]
        ] = queue.Queue()
        self._catalog_poll_job: str | None = None
        self._catalog_syncing = False
        # Whether the user has typed
        # in the course box since the last dropdown pick, and whether the list
        # is being filtered live while the user types (it stays open then).
        self._course_typing = False
        self._course_live_filter = False
        self._course_focus_job: str | None = None
        # Guards the grade box's auto-correct (typing "aa" becomes "AA")
        # against re-entering the preview trace while it rewrites the text.
        self._correcting_grade = False

        self.name_var = tk.StringVar(self)
        self.mode_var = tk.StringVar(self, value=MODE_GRADE)
        self._shown_mode = MODE_GRADE
        self.theme_var = tk.StringVar(self, value=self.theme_name)
        self.grade_var = tk.StringVar(self)
        self.score_var = tk.StringVar(self)
        self.credits_var = tk.StringVar(self)
        self.semester_var = tk.StringVar(self, value=self.semesters[0].name)
        self.target_gpa_var = tk.StringVar(self)
        self.target_remaining_ects_var = tk.StringVar(self)
        self.planner_tab_var = tk.StringVar(self, value=PLANNER_SCALE)

        self.title(f"{APP_NAME} {APP_VERSION}")
        self._set_window_icon()
        self._setup_window()
        self._build_ui()
        self._build_welcome()
        self._bind_events()
        self._apply_theme()

        self._restore_session(self._session_data)
        self._sync_semester_controls()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Start with a clean state and the cursor in the first field.
        self._refresh()
        self._update_preview()
        self._update_action_buttons()
        if self._session_path and not self._onboarded:
            self._show_welcome()
        else:
            self.name_entry.focus_set()

    def px(self, value: float) -> int:
        """Scale a 96-DPI pixel measurement for the current display."""
        return int(round(value * self.scale_factor))

    # -- window -------------------------------------------------------------

    def _set_window_icon(self) -> None:
        icon_path = resource_path(os.path.join("assets", "app.ico"))
        if os.path.exists(icon_path):
            try:
                self.iconbitmap(icon_path)
            except tk.TclError:
                pass

    def _min_window_height(self) -> int:
        """Tallest minimum that still fits on the current screen."""
        return min(self.px(800), max(self.px(620), self.winfo_screenheight() - self.px(80)))

    def _setup_window(self) -> None:
        min_height = self._min_window_height()
        saved = self._session_data.get("geometry")
        if isinstance(saved, str):
            match = _GEOMETRY_RE.match(saved.strip())
            if match and int(match.group(1)) >= 800 and int(match.group(2)) >= 600:
                saved_width = int(match.group(1))
                saved_height = int(match.group(2))
                if saved_width <= self.px(MIN_WINDOW_WIDTH) and saved_height <= self.px(800):
                    # Older versions opened at 1050x800, which felt cramped;
                    # treat that old default as no preference and use the new
                    # roomier default size (keeping the new position).
                    width, height = self._default_window_size(min_height)
                    x = max(0, int(match.group(3)))
                    y = max(0, int(match.group(4)))
                    self.geometry(f"{width}x{height}+{x}+{y}")
                    self.minsize(min(self.px(MIN_WINDOW_WIDTH), width), min_height)
                    return
                width = max(saved_width, self.px(MIN_WINDOW_WIDTH))
                # The semester toolbar needs a little more height than older
                # sessions remembered; never restore a window too short for it.
                height = max(saved_height, min_height)
                x, y = match.group(3), match.group(4)
                self.geometry(f"{width}x{height}{x}{y}")
                self.minsize(self.px(MIN_WINDOW_WIDTH), min_height)
                return
        width, height = self._default_window_size(min_height)
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        x = max(0, (screen_width - width) // 2)
        y = max(0, (screen_height - height) // 2 - self.px(20))
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(min(self.px(MIN_WINDOW_WIDTH), width), min_height)

    def _default_window_size(self, min_height: int) -> tuple[int, int]:
        """Roomier default window size, clamped to the current screen."""
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        width = min(
            self.px(DEFAULT_WINDOW_WIDTH),
            max(self.px(MIN_WINDOW_WIDTH), screen_width - self.px(60)),
        )
        height = min(
            self.px(DEFAULT_WINDOW_HEIGHT),
            max(min_height, screen_height - self.px(80)),
        )
        return width, height

    # -- session ------------------------------------------------------------

    def _current_geometry(self) -> str:
        geometry = self.geometry()
        match = _GEOMETRY_RE.match(geometry)
        if not match:
            return ""
        width, height = int(match.group(1)), int(match.group(2))
        if width < 800 or height < 600:
            return ""  # don't remember a withdrawn/minimised 1x1 window
        return geometry

    def _save_session(self) -> None:
        if not self._session_path:
            return
        data = {
            "version": SESSION_VERSION,
            "theme": self.theme_name,
            "geometry": self._current_geometry(),
            "onboarded": self._onboarded,
            "assistant_enabled": self._assistant_enabled,
            "semesters": [
                semester_to_session_dict(semester) for semester in self.semesters
            ],
            "active_semester": self.active_semester_index,
            # Kept for backwards compatibility with v1 sessions and tools that
            # read the active semester's courses directly.
            "courses": [course_to_session_dict(course) for course in self.courses],
            "target_gpa": self.target_gpa_var.get().strip(),
            "target_remaining_ects": self.target_remaining_ects_var.get().strip(),
        }
        try:
            folder = os.path.dirname(self._session_path)
            if folder:
                os.makedirs(folder, exist_ok=True)
            temp_path = f"{self._session_path}.tmp"
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2)
            os.replace(temp_path, self._session_path)
        except OSError:
            pass

    def _restore_session(self, data: dict[str, Any]) -> None:
        if not data:
            return
        self.semesters = session_semesters(data)
        raw_index = data.get("active_semester")
        if isinstance(raw_index, int) and not isinstance(raw_index, bool):
            active = max(0, min(raw_index, len(self.semesters) - 1))
        else:
            active = 0
        self.active_semester_index = active
        self.courses = self.semesters[active].courses

        target_gpa = data.get("target_gpa")
        if isinstance(target_gpa, str):
            self.target_gpa_var.set(target_gpa)
        target_remaining = data.get("target_remaining_ects")
        if isinstance(target_remaining, str):
            self.target_remaining_ects_var.set(target_remaining)

        # A v1 session (courses but no "onboarded" flag) belongs to a returning
        # user, so it should open straight into the calculator.
        onboarded = data.get("onboarded")
        if isinstance(onboarded, bool):
            self._onboarded = onboarded
        else:
            self._onboarded = bool(
                data.get("semesters") or data.get("courses") or data.get("version") == 1
            )
        assistant_enabled = data.get("assistant_enabled")
        self._assistant_enabled = (
            assistant_enabled if isinstance(assistant_enabled, bool) else True
        )
        self._apply_assistant_visibility()
        self._sync_semester_controls()

    def _on_close(self) -> None:
        self._closing = True
        if self._catalog_poll_job is not None:
            try:
                self.after_cancel(self._catalog_poll_job)
            except tk.TclError:
                pass
            self._catalog_poll_job = None
        self._save_session()
        self.destroy()

    # -- catalog server sync ------------------------------------------------

    def _apply_catalog_snapshot(
        self, snapshot: CatalogSnapshot, source: str
    ) -> None:
        """Swap in a new course list without touching what the user typed."""
        self.course_catalog = snapshot.courses
        self._catalog_revision = snapshot.revision
        self._catalog_updated_at = snapshot.updated_at
        self._catalog_source = source
        try:
            self.course_combo.configure(
                values=[course.choice for course in self.course_catalog]
            )
        except (AttributeError, tk.TclError):
            return
        if getattr(self, "_course_live_filter", False):
            self._refresh_course_dropdown()

    def refresh_course_catalog(self) -> bool:
        """Download the catalog once; keep cache/bundled data on failure."""
        if not self._catalog_url:
            return False
        try:
            snapshot = fetch_catalog_from_server(self._catalog_url)
        except CatalogError:
            return False
        self._apply_catalog_snapshot(snapshot, "server")
        if self._catalog_cache_path:
            save_catalog_cache(self._catalog_cache_path, snapshot)
        return True

    def refresh_course_catalog_async(self) -> None:
        """Refresh the course list in a worker thread without blocking the UI."""
        if not self._catalog_url or self._catalog_syncing or self._closing:
            return
        self._catalog_syncing = True
        url = self._catalog_url

        def worker() -> None:
            try:
                snapshot = fetch_catalog_from_server(url)
            except CatalogError:
                self._catalog_queue.put(("error", None))
            except Exception:  # pragma: no cover - defensive worker guard
                self._catalog_queue.put(("error", None))
            else:
                self._catalog_queue.put(("ok", snapshot))

        threading.Thread(
            target=worker, name="catalog-sync", daemon=True
        ).start()
        self._catalog_poll_job = self.after(
            CATALOG_POLL_MS, self._poll_catalog_queue
        )

    def _poll_catalog_queue(self) -> None:
        self._catalog_poll_job = None
        if self._closing:
            self._catalog_syncing = False
            return
        try:
            kind, payload = self._catalog_queue.get_nowait()
        except queue.Empty:
            try:
                self._catalog_poll_job = self.after(
                    CATALOG_POLL_MS, self._poll_catalog_queue
                )
            except tk.TclError:
                self._catalog_syncing = False
            return
        self._catalog_syncing = False
        if kind == "ok" and isinstance(payload, CatalogSnapshot):
            self._apply_catalog_snapshot(payload, "server")
            if self._catalog_cache_path:
                save_catalog_cache(self._catalog_cache_path, payload)

    # -- theming ------------------------------------------------------------

    def _track(self, widget: T, role: str) -> T:
        self._themed_widgets.setdefault(role, []).append(widget)
        return widget

    def _frame(self, parent: tk.Misc, role: str, **options: object) -> tk.Frame:
        return self._track(tk.Frame(parent, bd=0, **options), role)  # type: ignore[arg-type]

    def _label(
        self,
        parent: tk.Misc,
        role: str,
        text: str,
        font: tuple[object, ...],
        **options: object,
    ) -> tk.Label:
        return self._track(  # type: ignore[arg-type]
            tk.Label(parent, text=text, font=font, **options), role
        )

    def _make_card(self, parent: tk.Misc) -> tk.Frame:
        return self._frame(parent, "card", highlightthickness=1)

    def _draw_logo(self, canvas: tk.Canvas, size: int) -> None:
        """Draw the app emblem on a header canvas: a mortarboard in a disc."""
        s = float(size)
        c = s / 2.0
        accent = LIGHT_THEME.accent
        radius = c - max(1.5, s * 0.04)
        canvas.create_oval(
            c - radius,
            c - radius,
            c + radius,
            c + radius,
            fill="#FFFFFF",
            outline="#F3D3DC",
            width=max(2, round(s * 0.04)),
        )
        # Cap board (a wide diamond) and the cap body below it.
        board_y = c - s * 0.04
        half_w = s * 0.30
        half_h = s * 0.145
        canvas.create_polygon(
            c,
            board_y - half_h,
            c + half_w,
            board_y,
            c,
            board_y + half_h,
            c - half_w,
            board_y,
            fill=accent,
            outline=accent,
        )
        body_half = s * 0.15
        body_bottom = board_y + s * 0.215
        canvas.create_polygon(
            c - body_half,
            board_y + s * 0.01,
            c + body_half,
            board_y + s * 0.01,
            c + body_half * 0.82,
            body_bottom,
            c - body_half * 0.82,
            body_bottom,
            fill=accent,
            outline=accent,
        )
        # Tassel hanging from the right corner of the board.
        tassel_x = c + half_w * 0.9
        tassel_end = board_y + s * 0.20
        canvas.create_line(
            tassel_x,
            board_y + s * 0.015,
            tassel_x,
            tassel_end,
            fill=accent,
            width=max(2, round(s * 0.045)),
            capstyle=tk.ROUND,
        )
        dot = s * 0.045
        canvas.create_oval(
            tassel_x - dot,
            tassel_end - dot,
            tassel_x + dot,
            tassel_end + dot,
            fill=accent,
            outline=accent,
        )

    def set_theme(self, name: str) -> None:
        """Switch between the light and dark palettes."""
        if name not in THEMES:
            raise ValueError(f"Unknown theme: {name!r}")
        self.theme_var.set(name)
        self._on_theme_changed()

    def _on_theme_changed(self) -> None:
        name = self.theme_var.get()
        if name not in THEMES or name == self.theme_name:
            self.theme_var.set(self.theme_name)
            return
        self.theme_name = name
        self.theme = THEMES[name]
        self._apply_theme()

    def _feedback_color(self) -> str:
        theme = self.theme
        if self._feedback_kind == "accent":
            return theme.accent_text
        if self._feedback_kind == "error":
            return theme.danger_text
        return theme.muted

    def _paint(self, widget: tk.Misc, role: str) -> None:
        theme = self.theme
        if role == "window":
            widget.configure(bg=theme.bg)
        elif role == "card":
            widget.configure(
                bg=theme.card,
                highlightbackground=theme.border,
                highlightcolor=theme.border,
            )
        elif role == "card_plain":
            widget.configure(bg=theme.card)
        elif role == "header":
            widget.configure(bg=theme.header_bg)
        elif role == "title":
            widget.configure(bg=theme.card, fg=theme.ink)
        elif role == "muted":
            widget.configure(bg=theme.card, fg=theme.muted)
        elif role == "accent_text":
            widget.configure(bg=theme.card, fg=theme.accent_text)
        elif role == "danger_text":
            widget.configure(bg=theme.card, fg=theme.danger_text)
        elif role == "plan":
            # Planner labels pick their final colour from the plan status in
            # _update_target_plan; this is just the neutral starting point.
            widget.configure(bg=theme.card, fg=theme.ink)
        elif role == "plan_panel":
            widget.configure(
                bg=theme.mode_bg,
                highlightbackground=theme.border,
                highlightcolor=theme.border,
            )
        elif role == "plan_panel_caption":
            widget.configure(bg=theme.mode_bg, fg=theme.muted)
        elif role == "plan_status":
            # Recoloured by _update_target_plan from the plan status.
            widget.configure(bg=theme.mode_bg, fg=theme.muted)
        elif role == "plan_hero":
            # Recoloured by _update_target_plan from the plan status.
            widget.configure(bg=theme.mode_bg, fg=theme.muted)
        elif role == "plan_hero_caption":
            widget.configure(bg=theme.mode_bg, fg=theme.ink)
        elif role == "plan_detail":
            # Recoloured by _update_target_plan (ink for a plan, muted when
            # the tile is showing its placeholder).
            widget.configure(bg=theme.mode_bg, fg=theme.ink)
        elif role == "window_danger":
            widget.configure(bg=theme.bg, fg=theme.danger_text)
        elif role == "window_title":
            widget.configure(bg=theme.bg, fg=theme.ink)
        elif role == "window_muted":
            widget.configure(bg=theme.bg, fg=theme.muted)
        elif role == "window_accent":
            widget.configure(bg=theme.bg, fg=theme.accent_text)
        elif role == "feedback":
            widget.configure(bg=theme.card, fg=self._feedback_color())
        elif role == "header_title":
            widget.configure(bg=theme.header_bg, fg=theme.header_fg)
        elif role == "on_header":
            widget.configure(bg=theme.header_bg, fg=theme.header_muted)
        elif role == "badge":
            widget.configure(bg=theme.badge_bg, fg=theme.badge_fg)
        elif role == "result":
            widget.configure(bg=theme.result_bg)
        elif role == "divider":
            widget.configure(bg=theme.result_divider)
        elif role == "result_caption":
            widget.configure(bg=theme.result_bg, fg=theme.result_muted)
        elif role == "result_value":
            widget.configure(bg=theme.result_bg, fg=theme.result_fg)

    def _apply_theme(self) -> None:
        """Repaint every ttk style, Tk widget and tag with the current theme."""
        theme = self.theme
        self.configure(bg=theme.bg)
        self._setup_styles()
        for role, widgets in self._themed_widgets.items():
            for widget in widgets:
                self._paint(widget, role)

        # The combobox dropdown is a native listbox, so its colours come from
        # the option database rather than from a ttk style.
        self.option_add("*TCombobox*Listbox.background", theme.card)
        self.option_add("*TCombobox*Listbox.foreground", theme.ink)
        self.option_add("*TCombobox*Listbox.selectBackground", theme.selection_bg)
        self.option_add("*TCombobox*Listbox.selectForeground", theme.ink)
        self.option_add("*TCombobox*Listbox.font", (FONT, 10))

        # Treeview tags are set explicitly as well as in the style map so row
        # highlights stay readable on every Tk build.
        self.course_tree.tag_configure(
            "selected", background=theme.selection_bg, foreground=theme.ink
        )
        self.scale_tree.tag_configure(
            "highlight", background=theme.accent_soft, foreground=theme.ink
        )
        # Canvas items are not part of _themed_widgets, so redraw the meter
        # and the assistant mascot in the new colours.
        self._draw_gpa_meter()
        self._draw_assistant()
        # Plan labels pick their colour from the result status, not a role.
        if hasattr(self, "target_semester_plan_label"):
            self._update_target_plan()

    # -- animation ----------------------------------------------------------

    def _animations_enabled(self) -> bool:
        """Animations run only while the window is actually on screen."""
        try:
            return bool(self.winfo_viewable())
        except tk.TclError:
            return False

    def _cancel_animation(self, key: str) -> None:
        job = self._anim_jobs.pop(key, None)
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass

    def _tween(
        self,
        key: str,
        start: float,
        end: float,
        on_frame: Any,
        duration_ms: int = ANIMATION_DURATION_MS,
    ) -> None:
        """Ease a number from ``start`` to ``end`` over ``duration_ms``.

        ``on_frame(value, is_last)`` is called for every step. Ease-out cubic
        makes the value rush towards the target and settle gently. The job is
        stored under ``key`` so a new animation replaces the old one cleanly.
        """
        self._cancel_animation(key)
        if key in ("gpa", "cgpa", "welcome"):
            self._anim_targets[key] = end
        frames = max(1, int(round(duration_ms / ANIMATION_INTERVAL_MS)))
        state = {"frame": 0}

        def step() -> None:
            self._anim_jobs.pop(key, None)
            try:
                if not self.winfo_exists():
                    return
            except tk.TclError:
                return
            state["frame"] += 1
            progress = min(1.0, state["frame"] / frames)
            eased = 1.0 - (1.0 - progress) ** 3
            value = (
                end if progress >= 1.0 else start + (end - start) * eased
            )
            try:
                on_frame(value, progress >= 1.0)
            except tk.TclError:
                return
            if progress < 1.0:
                self._anim_jobs[key] = self.after(ANIMATION_INTERVAL_MS, step)
            else:
                self._anim_targets.pop(key, None)

        self._anim_jobs[key] = self.after(ANIMATION_INTERVAL_MS, step)

    def _animate_metric(
        self,
        key: str,
        label: tk.Label,
        target: float | None,
        on_frame: Any = None,
    ) -> None:
        """Show ``target`` (two decimals) on a label, counting up to it.

        ``None`` shows an em dash. When the window is not visible, or the
        label already shows the target, the final text is set immediately so
        tests and scripts always read settled values.
        """
        current = self._anim_values.get(key)
        if target is None:
            self._cancel_animation(key)
            self._anim_targets.pop(key, None)
            self._anim_values.pop(key, None)
            label.configure(text="\u2014")
            if on_frame is not None:
                on_frame(None)
            return
        target = float(target)
        if not self._animations_enabled() or current == target:
            self._cancel_animation(key)
            self._anim_targets.pop(key, None)
            self._anim_values[key] = target
            label.configure(text=f"{target:.2f}")
            if on_frame is not None:
                on_frame(target)
            return
        start = 0.0 if current is None else current

        def frame(value: float, last: bool) -> None:
            shown = target if last else value
            self._anim_values[key] = shown
            label.configure(text=f"{shown:.2f}")
            if on_frame is not None:
                on_frame(shown)

        self._tween(key, start, target, frame)

    def _on_meter_configure(self, _event: object | None = None) -> None:
        self._draw_gpa_meter()

    def _set_meter_fraction(self, fraction: float) -> None:
        self._gpa_meter_fraction = max(0.0, min(1.0, fraction))
        self._draw_gpa_meter()

    def _draw_gpa_meter(self) -> None:
        canvas = getattr(self, "gpa_meter", None)
        if canvas is None:
            return
        try:
            canvas.delete("all")
            width = canvas.winfo_width()
            height = canvas.winfo_height()
            if height <= 1:
                height = int(float(canvas.cget("height")))
        except tk.TclError:
            return
        if width <= 1:
            width = self.px(320)
        height = max(2, height)
        middle = height / 2.0
        inset = height / 2.0
        theme = self.theme
        # Track: the full 0.00 - 4.00 range.
        canvas.create_line(
            inset,
            middle,
            width - inset,
            middle,
            width=height,
            fill=theme.result_track,
            capstyle=tk.ROUND,
        )
        fraction = max(0.0, min(1.0, self._gpa_meter_fraction))
        if fraction > 0.005:
            end = inset + (width - 2 * inset) * fraction
            canvas.create_line(
                inset,
                middle,
                max(inset, end),
                middle,
                width=height,
                fill=theme.result_bar,
                capstyle=tk.ROUND,
            )

    def _animate_gpa(self, value: float | None) -> None:
        """Count the big GPA number (and its meter) to ``value``."""
        if value is None:
            self._animate_metric("gpa", self.gpa_value_label, None)
            self._drop_meter()
            return

        def follow(shown: float) -> None:
            self._set_meter_fraction(shown / 4.0)

        self._animate_metric("gpa", self.gpa_value_label, value, follow)

    def _drop_meter(self) -> None:
        if not self._animations_enabled() or self._gpa_meter_fraction <= 0.0:
            self._cancel_animation("meter")
            self._set_meter_fraction(0.0)
            return
        self._tween(
            "meter",
            self._gpa_meter_fraction,
            0.0,
            lambda value, _last: self._set_meter_fraction(value),
            duration_ms=220,
        )

    def _finish_animations(self) -> None:
        """Jump every running animation to its final value (used on hide).

        When the window is withdrawn or minimised there is no point animating
        unseen frames, and anyone reading the labels (tests, scripts) gets the
        settled values straight away.
        """
        if not hasattr(self, "gpa_value_label"):
            return
        had_meter_job = "meter" in self._anim_jobs
        for key in list(self._anim_jobs):
            self._cancel_animation(key)
        targets = dict(self._anim_targets)
        self._anim_targets.clear()
        for key, target in targets.items():
            if key == "gpa":
                self._anim_values["gpa"] = target
                self.gpa_value_label.configure(text=f"{target:.2f}")
                self._set_meter_fraction(max(0.0, min(1.0, target / 4.0)))
            elif key == "cgpa":
                self._anim_values["cgpa"] = target
                self.cgpa_value_label.configure(text=f"{target:.2f}")
            elif key == "welcome":
                self.welcome_preview_value_label.configure(
                    text=f"{WELCOME_PREVIEW_GPA:.2f}"
                )
        if had_meter_job and "gpa" not in targets:
            self._set_meter_fraction(0.0)

    def withdraw(self) -> None:
        """Hide the window; any running animation settles immediately."""
        super().withdraw()
        self._finish_animations()

    def destroy(self) -> None:
        """Stop pending animations, hover hints and voice clips before tearing down Tk."""
        for key in list(getattr(self, "_anim_jobs", {})):
            self._cancel_animation(key)
        for tip in getattr(self, "_tooltips", []):
            try:
                tip._hide()
            except tk.TclError:
                pass
        close_job = getattr(self, "_assistant_close_job", None)
        if close_job is not None:
            self._assistant_close_job = None
            try:
                self.after_cancel(close_job)
            except tk.TclError:
                pass
        focus_job = getattr(self, "_course_focus_job", None)
        if focus_job is not None:
            self._course_focus_job = None
            try:
                self.after_cancel(focus_job)
            except tk.TclError:
                pass
        self._stop_assistant_voice()
        super().destroy()

    def _on_window_unmap(self, event: object | None = None) -> None:
        widget = getattr(event, "widget", None)
        if widget is not None and widget is not self:
            return
        try:
            if self.state() != "normal" or not self.winfo_viewable():
                self._finish_animations()
        except tk.TclError:
            pass

    def _play_welcome_animation(self) -> None:
        """Count the starter-preview GPA up once the welcome screen is shown."""
        self._anim_jobs.pop("welcome_start", None)
        if not self._welcome_visible or not self._animations_enabled():
            return
        self.welcome_preview_value_label.configure(text="0.00")

        def frame(value: float, last: bool) -> None:
            shown = WELCOME_PREVIEW_GPA if last else value
            self.welcome_preview_value_label.configure(text=f"{shown:.2f}")

        self._tween(
            "welcome", 0.0, WELCOME_PREVIEW_GPA, frame, duration_ms=650
        )

    def _setup_styles(self) -> None:
        theme = self.theme
        px = self.px
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(
            "TEntry",
            fieldbackground=theme.field_bg,
            foreground=theme.ink,
            insertcolor=theme.ink,
            selectbackground=theme.selection_bg,
            selectforeground=theme.ink,
            bordercolor=theme.border,
            lightcolor=theme.border,
            darkcolor=theme.border,
            padding=(px(8), px(6)),
        )
        style.map(
            "TEntry",
            fieldbackground=[("focus", theme.field_focus_bg)],
            bordercolor=[("focus", theme.accent)],
            lightcolor=[("focus", theme.accent)],
            darkcolor=[("focus", theme.accent)],
        )
        # An entry whose value could not be used (for example a target GPA
        # above 4.00 or a non-numeric ECTS value) turns red so the error hint
        # clearly points at the field to fix.
        style.configure(
            "Invalid.TEntry",
            fieldbackground=theme.danger_bg,
            foreground=theme.ink,
            insertcolor=theme.ink,
            selectbackground=theme.selection_bg,
            selectforeground=theme.ink,
            bordercolor=theme.danger_text,
            lightcolor=theme.danger_text,
            darkcolor=theme.danger_text,
            padding=(px(8), px(6)),
        )
        style.map(
            "Invalid.TEntry",
            fieldbackground=[("focus", theme.danger_bg)],
            bordercolor=[("focus", theme.danger_text)],
            lightcolor=[("focus", theme.danger_text)],
            darkcolor=[("focus", theme.danger_text)],
        )

        style.configure(
            "TCombobox",
            fieldbackground=theme.field_bg,
            background=theme.field_bg,
            foreground=theme.ink,
            arrowcolor=theme.muted,
            selectbackground=theme.field_bg,
            selectforeground=theme.ink,
            bordercolor=theme.border,
            lightcolor=theme.border,
            darkcolor=theme.border,
            padding=(px(8), px(6)),
        )
        style.map(
            "TCombobox",
            fieldbackground=[
                ("readonly", theme.field_bg),
                ("focus", theme.field_focus_bg),
            ],
            foreground=[("readonly", theme.ink)],
            selectbackground=[("readonly", theme.field_bg)],
            selectforeground=[("readonly", theme.ink)],
            background=[
                ("pressed", theme.mode_pressed_bg),
                ("active", theme.field_focus_bg),
            ],
            arrowcolor=[("active", theme.accent_text)],
            bordercolor=[("focus", theme.accent)],
            lightcolor=[("focus", theme.accent)],
            darkcolor=[("focus", theme.accent)],
        )

        style.configure(
            "Mode.Toolbutton",
            background=theme.mode_bg,
            foreground=theme.muted,
            font=(FONT, 9, "bold"),
            borderwidth=0,
            focusthickness=0,
            padding=(px(9), px(4)),
            anchor="center",
            relief="flat",
        )
        style.map(
            "Mode.Toolbutton",
            background=[
                ("selected", theme.accent),
                ("pressed", theme.mode_pressed_bg),
                ("active", theme.mode_active_bg),
            ],
            foreground=[
                ("selected", "#FFFFFF"),
                ("active", theme.ink),
            ],
            relief=[
                ("selected", "flat"),
                ("pressed", "flat"),
                ("active", "flat"),
            ],
        )

        # Quick-pick target GPA chips in the Target GPA tab.
        style.configure(
            "Chip.Toolbutton",
            background=theme.mode_bg,
            foreground=theme.ink,
            font=(FONT, 8, "bold"),
            borderwidth=0,
            focusthickness=0,
            padding=(px(7), px(3)),
            anchor="center",
            relief="flat",
        )
        style.map(
            "Chip.Toolbutton",
            background=[
                ("selected", theme.accent),
                ("pressed", theme.mode_pressed_bg),
                ("active", theme.mode_active_bg),
            ],
            foreground=[
                ("selected", "#FFFFFF"),
                ("active", theme.ink),
            ],
            relief=[
                ("selected", "flat"),
                ("pressed", "flat"),
                ("active", "flat"),
            ],
        )

        # Light / Dark switch in the header: the active choice is a white pill
        # so it stands out against the burgundy bar in both themes.
        style.configure(
            "HeaderSeg.Toolbutton",
            background=theme.header_seg_bg,
            foreground=theme.header_seg_fg,
            font=(FONT, 9, "bold"),
            borderwidth=0,
            focusthickness=0,
            padding=(px(11), px(5)),
            anchor="center",
            relief="flat",
        )
        style.map(
            "HeaderSeg.Toolbutton",
            background=[
                ("selected", theme.header_seg_active_bg),
                ("pressed", theme.header_seg_pressed),
                ("active", theme.header_seg_pressed),
            ],
            foreground=[
                ("selected", theme.header_seg_active_fg),
                ("active", theme.header_fg),
            ],
            relief=[
                ("selected", "flat"),
                ("pressed", "flat"),
                ("active", "flat"),
            ],
        )

        style.configure(
            "Accent.TButton",
            background=theme.accent,
            foreground="#FFFFFF",
            font=(FONT, 10, "bold"),
            borderwidth=0,
            focusthickness=0,
            padding=(px(14), px(8)),
        )
        style.map(
            "Accent.TButton",
            background=[
                ("disabled", theme.accent_disabled),
                ("pressed", theme.accent_pressed),
                ("active", theme.accent_hover),
            ],
            foreground=[
                ("disabled", theme.accent_disabled_fg),
                ("active", "#FFFFFF"),
            ],
        )

        style.configure(
            "Secondary.TButton",
            background=theme.secondary_bg,
            foreground=theme.secondary_fg,
            font=(FONT, 9, "bold"),
            borderwidth=0,
            focusthickness=0,
            padding=(px(10), px(6)),
        )
        style.map(
            "Secondary.TButton",
            background=[
                ("disabled", theme.secondary_disabled_bg),
                ("pressed", theme.secondary_pressed),
                ("active", theme.secondary_hover),
            ],
            foreground=[("disabled", theme.secondary_disabled_fg)],
        )

        # Text-only link button (for example "Clear" beside the target chips).
        style.configure(
            "Link.TButton",
            background=theme.card,
            foreground=theme.accent_text,
            font=(FONT, 8, "bold"),
            borderwidth=0,
            focusthickness=0,
            padding=(px(4), px(2)),
            relief="flat",
        )
        style.map(
            "Link.TButton",
            background=[
                ("pressed", theme.card),
                ("active", theme.card),
                ("disabled", theme.card),
            ],
            foreground=[
                ("disabled", theme.muted),
                ("pressed", theme.accent_hover),
                ("active", theme.accent_hover),
            ],
            relief=[
                ("pressed", "flat"),
                ("active", "flat"),
                ("disabled", "flat"),
            ],
        )

        style.configure(
            "Danger.TButton",
            background=theme.danger_bg,
            foreground=theme.danger_fg,
            font=(FONT, 9, "bold"),
            borderwidth=0,
            focusthickness=0,
            padding=(px(10), px(6)),
        )
        style.map(
            "Danger.TButton",
            background=[
                ("disabled", theme.danger_disabled_bg),
                ("pressed", theme.danger_pressed),
                ("active", theme.danger_hover),
            ],
            foreground=[("disabled", theme.danger_disabled_fg)],
        )

        # Buttons and entries that sit on the dark result panel.
        style.configure(
            "Result.TButton",
            background=theme.result_button_bg,
            foreground=theme.result_button_fg,
            font=(FONT, 8, "bold"),
            borderwidth=0,
            focusthickness=0,
            padding=(px(10), px(5)),
        )
        style.map(
            "Result.TButton",
            background=[
                ("pressed", theme.result_button_pressed),
                ("active", theme.result_button_hover),
            ],
            foreground=[("active", theme.result_button_fg)],
        )

        style.configure(
            "Result.TEntry",
            fieldbackground=theme.result_bg,
            foreground=theme.result_fg,
            insertcolor=theme.result_fg,
            selectbackground=theme.result_button_bg,
            selectforeground=theme.result_button_fg,
            bordercolor=theme.result_divider,
            lightcolor=theme.result_divider,
            darkcolor=theme.result_divider,
            padding=(px(6), px(4)),
        )
        style.map(
            "Result.TEntry",
            fieldbackground=[("focus", theme.result_bg)],
            bordercolor=[("focus", theme.result_button_fg)],
            lightcolor=[("focus", theme.result_button_fg)],
            darkcolor=[("focus", theme.result_button_fg)],
        )

        style.configure(
            "Treeview",
            background=theme.tree_bg,
            fieldbackground=theme.tree_field_bg,
            foreground=theme.tree_fg,
            rowheight=px(29),
            font=(FONT, 9),
            borderwidth=0,
            relief="flat",
        )
        # The static grading-scale table uses slightly tighter rows so the
        # whole right-hand column fits on smaller laptop screens.
        style.configure("Scale.Treeview", rowheight=px(22))
        style.map(
            "Treeview",
            background=[("selected", theme.selection_bg)],
            foreground=[("selected", theme.tree_fg)],
        )
        style.configure(
            "Treeview.Heading",
            background=theme.heading_bg,
            foreground=theme.heading_fg,
            font=(FONT, 9, "bold"),
            relief="flat",
            padding=(px(5), px(7)),
            borderwidth=0,
        )
        style.map(
            "Treeview.Heading",
            background=[("active", theme.heading_active_bg)],
            foreground=[("active", theme.heading_fg)],
        )
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

        style.configure(
            "Vertical.TScrollbar",
            background=theme.scrollbar_bg,
            troughcolor=theme.scrollbar_trough,
            bordercolor=theme.scrollbar_trough,
            darkcolor=theme.scrollbar_bg,
            lightcolor=theme.scrollbar_bg,
            arrowcolor=theme.scrollbar_arrow,
            relief="flat",
            width=px(11),
        )
        style.map(
            "Vertical.TScrollbar",
            background=[
                ("pressed", theme.accent_pressed),
                ("active", theme.accent),
            ],
            arrowcolor=[("active", theme.accent_text)],
        )

    # -- layout -------------------------------------------------------------

    def _build_ui(self) -> None:
        self._build_header()
        self._build_semester_bar()

        px = self.px
        body = self._frame(self, "window")
        body.pack(fill="both", expand=True, padx=px(20), pady=(px(12), px(16)))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=3, uniform="body")
        body.columnconfigure(1, weight=2, uniform="body")

        left = self._frame(body, "window")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, px(7)))
        left.rowconfigure(1, weight=1)
        left.columnconfigure(0, weight=1)

        right = self._frame(body, "window")
        right.grid(row=0, column=1, sticky="nsew", padx=(px(7), 0))
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)

        self._build_add_card(left)
        self._build_courses_card(left)
        self._build_result_card(right)
        self._build_scale_card(right)

    def _build_header(self) -> None:
        px = self.px
        header = self._frame(self, "header", height=px(HEADER_HEIGHT))
        header.pack(fill="x")
        header.pack_propagate(False)

        inner = self._frame(header, "header")
        inner.pack(fill="both", expand=True, padx=px(24))

        brand = self._frame(inner, "header")
        brand.pack(side="left", fill="y")

        # A simple mortarboard emblem sits inside a white disc on the header.
        self.logo_canvas = self._track(
            tk.Canvas(
                brand, width=px(52), height=px(52), highlightthickness=0, bd=0
            ),
            "header",
        )
        self.logo_canvas.pack(side="left", pady=px(20))
        self._draw_logo(self.logo_canvas, px(52))

        titles = self._frame(brand, "header")
        titles.pack(side="left", fill="y", padx=(12, 0))
        self._label(
            titles, "on_header", APP_EYEBROW, (FONT, 8, "bold")
        ).pack(anchor="w", pady=(px(21), 0))
        self._label(
            titles,
            "header_title",
            APP_NAME,
            (FONT, 19, "bold"),
        ).pack(anchor="w")

        controls = self._frame(inner, "header")
        controls.pack(side="right", anchor="center")

        controls_row = self._frame(controls, "header")
        controls_row.pack(anchor="e")

        theme_switch = self._frame(controls_row, "header")
        theme_switch.pack(side="left", padx=(0, px(14)))
        self._label(theme_switch, "on_header", "Theme", (FONT, 9)).pack(
            side="left", padx=(0, px(8))
        )
        self.theme_light_button = ttk.Radiobutton(
            theme_switch,
            text="Light",
            value=THEME_LIGHT,
            variable=self.theme_var,
            style="HeaderSeg.Toolbutton",
            command=self._on_theme_changed,
            cursor="hand2",
        )
        self.theme_light_button.pack(side="left")
        self.theme_dark_button = ttk.Radiobutton(
            theme_switch,
            text="Dark",
            value=THEME_DARK,
            variable=self.theme_var,
            style="HeaderSeg.Toolbutton",
            command=self._on_theme_changed,
            cursor="hand2",
        )
        self.theme_dark_button.pack(side="left", padx=(px(3), 0))

        self._label(
            controls_row,
            "badge",
            "WEIGHTED  \u2022  4.00 SCALE",
            (FONT, 8, "bold"),
            padx=px(12),
            pady=px(7),
        ).pack(side="left")

        # Credit sits on the right-hand side of the header, under the
        # controls, so the brand block stays clean.
        self.credit_label = self._label(
            controls,
            "on_header",
            APP_CREDIT,
            (FONT, 8, "bold"),
        )
        self.credit_label.pack(anchor="e", pady=(px(5), 0))

    def _build_semester_bar(self) -> None:
        """Toolbar for moving between semesters and starting a new one."""
        px = self.px
        bar = self._frame(self, "window")
        bar.pack(fill="x", padx=px(20), pady=(px(12), 0))

        left = self._frame(bar, "window")
        left.pack(side="left")

        self._label(
            left, "window_muted", "SEMESTER", (FONT, 8, "bold")
        ).pack(side="left", padx=(0, px(8)))

        self.prev_semester_button = ttk.Button(
            left,
            text="\u2039",
            width=2,
            style="Secondary.TButton",
            command=self._previous_semester,
            cursor="hand2",
        )
        self.prev_semester_button.pack(side="left")

        self.semester_combo = ttk.Combobox(
            left,
            textvariable=self.semester_var,
            state="readonly",
            width=20,
            font=(FONT, 10),
        )
        self.semester_combo.pack(side="left", padx=px(6))
        self.semester_combo.bind("<<ComboboxSelected>>", self._on_semester_selected)

        self.next_semester_button = ttk.Button(
            left,
            text="\u203a",
            width=2,
            style="Secondary.TButton",
            command=self._next_semester,
            cursor="hand2",
        )
        self.next_semester_button.pack(side="left")

        self.new_semester_button = ttk.Button(
            left,
            text="New semester",
            style="Accent.TButton",
            command=self._new_semester,
            cursor="hand2",
        )
        self.new_semester_button.pack(side="left", padx=(px(10), 0))

        self.rename_semester_button = ttk.Button(
            left,
            text="Rename",
            style="Secondary.TButton",
            command=self._rename_semester,
            cursor="hand2",
        )
        self.rename_semester_button.pack(side="left", padx=(px(6), 0))

        self.delete_semester_button = ttk.Button(
            left,
            text="Delete",
            style="Danger.TButton",
            command=self._delete_semester,
            cursor="hand2",
        )
        self.delete_semester_button.pack(side="left", padx=(px(6), 0))

        self.semester_summary_label = self._label(
            bar,
            "window_muted",
            "1 semester \u00b7 0 ECTS",
            (FONT, 9),
        )
        self.semester_summary_label.pack(side="right")

        # Hover hints make the small controls easier to discover.
        self._tooltips.extend(
            (
                _Tooltip(
                    self.prev_semester_button, self, "Previous semester  (Alt+Left)"
                ),
                _Tooltip(
                    self.next_semester_button, self, "Next semester  (Alt+Right)"
                ),
                _Tooltip(
                    self.semester_combo, self, "Switch between your saved semesters"
                ),
                _Tooltip(
                    self.new_semester_button,
                    self,
                    "Keep this semester and start a new one  (Ctrl+N)",
                ),
                _Tooltip(self.rename_semester_button, self, "Give this semester a name"),
                _Tooltip(
                    self.delete_semester_button,
                    self,
                    "Delete this semester and its subjects  (asks first)",
                ),
            )
        )

    def _build_add_card(self, parent: tk.Misc) -> None:
        px = self.px
        card = self._make_card(parent)
        card.grid(row=0, column=0, sticky="ew")

        inner = self._frame(card, "card_plain")
        inner.pack(fill="x", padx=px(16), pady=px(14))
        inner.columnconfigure(0, weight=2, uniform="fields")
        inner.columnconfigure(1, weight=1, uniform="fields")
        inner.columnconfigure(2, weight=1, uniform="fields")

        self.add_title_label = self._label(
            inner, "title", "Add a subject", (FONT, 12, "bold")
        )
        self.add_title_label.grid(row=0, column=0, sticky="w", pady=(0, px(9)))

        # Segmented toggle: "By grade" shows a grade dropdown, "By score"
        # shows a numeric score box. Both produce the same Course/grade.
        mode_switch = self._frame(inner, "card_plain")
        mode_switch.grid(
            row=0, column=1, columnspan=2, sticky="e", pady=(0, px(9))
        )
        self.mode_grade_button = ttk.Radiobutton(
            mode_switch,
            text="By grade",
            value=MODE_GRADE,
            variable=self.mode_var,
            style="Mode.Toolbutton",
            command=self._on_mode_changed,
            cursor="hand2",
        )
        self.mode_grade_button.pack(side="left")
        self.mode_score_button = ttk.Radiobutton(
            mode_switch,
            text="By score",
            value=MODE_SCORE,
            variable=self.mode_var,
            style="Mode.Toolbutton",
            command=self._on_mode_changed,
            cursor="hand2",
        )
        self.mode_score_button.pack(side="left", padx=(px(3), 0))
        self._tooltips.extend(
            (
                _Tooltip(
                    self.mode_grade_button,
                    self,
                    "Type or pick a letter grade (AA to FF, or NA)",
                ),
                _Tooltip(
                    self.mode_score_button,
                    self,
                    "Type a score out of 100 and it converts to a letter grade",
                ),
            )
        )

        self.course_label = self._label(
            inner,
            "muted",
            "Course (pick or type)",
            (FONT, 9),
        )
        self.course_label.grid(
            row=1, column=0, sticky="w", padx=(0, px(10)), pady=(0, px(4))
        )

        self.input_label = self._label(
            inner, "muted", "Predicted grade", (FONT, 9)
        )
        self.input_label.grid(
            row=1, column=1, sticky="w", padx=(0, px(10)), pady=(0, px(4))
        )

        # GPA weights are the ECTS values of each course, never local credit
        # hours; the notice under the button spells this out on every screen.
        self._label(inner, "muted", "ECTS value", (FONT, 9)).grid(
            row=1, column=2, sticky="w", pady=(0, px(4))
        )

        # Editable dropdown backed by assets/course_catalog.csv: picking a
        # course fills in its name and ECTS below; typing filters the list,
        # and anything not in the list can still be typed by hand.
        self.course_combo = ttk.Combobox(
            inner,
            textvariable=self.name_var,
            values=[course.choice for course in self.course_catalog],
            width=22,
            font=(FONT, 10),
            postcommand=self._on_course_dropdown,
        )
        self.course_combo.grid(row=2, column=0, sticky="ew", padx=(0, px(10)))
        # Alias kept so focus/select/error handling treats the course box like
        # the plain name entry it replaces.
        self.name_entry = self.course_combo
        self._widen_course_dropdown()
        self._tooltips.append(
            _Tooltip(
                self.course_combo,
                self,
                "Pick a course to fill in its ECTS, or type any name yourself",
            )
        )

        # Both inputs share the same grid cell; _sync_mode_widgets shows
        # whichever one belongs to the selected mode. The grade box accepts
        # typing ("aa" is corrected to "AA") as well as picking from the list.
        self.grade_combo = ttk.Combobox(
            inner,
            textvariable=self.grade_var,
            values=GRADE_CODES,
            width=8,
            font=(FONT, 10),
        )
        self.grade_combo.grid(row=2, column=1, sticky="ew", padx=(0, px(10)))

        self.score_entry = ttk.Entry(
            inner, textvariable=self.score_var, width=8, font=(FONT, 10)
        )
        self.score_entry.grid(row=2, column=1, sticky="ew", padx=(0, px(10)))

        self.credits_entry = ttk.Entry(
            inner, textvariable=self.credits_var, width=8, font=(FONT, 10)
        )
        self.credits_entry.grid(row=2, column=2, sticky="ew")

        self.feedback_label = self._label(
            inner,
            "feedback",
            PREVIEW_HINT_GRADE,
            (FONT, 9),
            anchor="w",
            justify="left",
            wraplength=px(390),
        )
        self.feedback_label.grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(px(10), 0)
        )

        self.add_button = ttk.Button(
            inner,
            text="Add subject",
            style="Accent.TButton",
            command=self._add_course,
            cursor="hand2",
        )
        self.add_button.grid(
            row=3, column=2, sticky="ew", padx=(px(8), 0), pady=(px(10), 0)
        )

        self.ects_notice_label = self._label(
            inner,
            "danger_text",
            ECTS_NOTICE_TEXT,
            (FONT, 8, "bold"),
            anchor="w",
            justify="left",
            wraplength=px(390),
        )
        self.ects_notice_label.grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(px(8), 0)
        )

        self._sync_mode_widgets()

    def _build_courses_card(self, parent: tk.Misc) -> None:
        px = self.px
        card = self._make_card(parent)
        card.grid(row=1, column=0, sticky="nsew", pady=(px(14), 0))

        inner = self._frame(card, "card_plain")
        inner.pack(fill="both", expand=True, padx=px(16), pady=px(14))

        top = self._frame(inner, "card_plain")
        top.pack(fill="x")
        self._label(
            top, "title", "Courses this semester", (FONT, 12, "bold")
        ).pack(side="left")
        self.count_label = self._label(top, "muted", "0 subjects", (FONT, 9))
        self.count_label.pack(side="right", pady=(px(4), 0))
        # Mr. Papers is optional: this button hides him (and frees his strip)
        # or brings him back. The choice is saved in the session.
        self.assistant_toggle_button = ttk.Button(
            top,
            text="Hide Mr. Papers",
            style="Secondary.TButton",
            command=self._toggle_assistant,
            cursor="hand2",
        )
        self.assistant_toggle_button.pack(side="right", padx=(0, px(10)))
        self._assistant_toggle_tooltip = _Tooltip(
            self.assistant_toggle_button,
            self,
            "Hide Mr. Papers for a calmer calculator",
        )
        self._tooltips.append(self._assistant_toggle_tooltip)

        # The action buttons and the assistant are packed from the bottom up
        # before the course table, so they always keep their height and stay
        # visible even when the window is short; the table takes what is left
        # and scrolls its rows.
        actions = self._frame(inner, "card_plain")
        actions.pack(side="bottom", fill="x")

        self.assistant_frame = self._frame(inner, "card_plain")
        self.assistant_frame.pack(side="bottom", fill="x", pady=(0, px(8)))

        table_frame = self._frame(inner, "card_plain")
        self.course_table_frame = table_frame
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        columns = (
            "subject",
            "grade",
            "credits",
            "coefficient",
            "ects",
            "quality",
        )
        self.course_tree = ttk.Treeview(
            table_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
            height=7,
        )
        column_settings = (
            ("Subject", 150, 90, True, "w"),
            ("Grade", 78, 64, False, "center"),
            ("ECTS", 52, 46, False, "center"),
            ("Coeff.", 56, 46, False, "center"),
            ("ECTS grade", 74, 62, False, "center"),
            ("Quality pts", 86, 74, False, "center"),
        )
        for column, (heading, width, minwidth, stretch, anchor) in zip(
            columns, column_settings
        ):
            # Keep the wide Subject heading aligned with its left-aligned cells.
            self.course_tree.heading(column, text=heading, anchor=anchor)
            self.course_tree.column(
                column,
                width=px(width),
                minwidth=px(minwidth),
                stretch=stretch,
                anchor=anchor,
            )

        self.course_scrollbar = ttk.Scrollbar(
            table_frame, orient="vertical", command=self.course_tree.yview
        )
        self.course_tree.configure(yscrollcommand=self._on_course_yscroll)
        self.course_tree.grid(row=0, column=0, sticky="nsew")
        self.course_scrollbar.grid(row=0, column=1, sticky="ns")

        self.empty_label = self._label(
            table_frame,
            "muted",
            "No subjects yet\nAdd your first subject above to see your GPA.",
            (FONT, 10),
            justify="center",
        )

        # The stick-man assistant sits at the bottom of the card, between the
        # course table and the action buttons: mascot on the left, tip bubble
        # to its right. It is drawn live on one canvas, so it stays sharp at
        # any size and follows the Light / Dark theme.
        self.assistant_canvas = tk.Canvas(
            self.assistant_frame,
            height=px(ASSISTANT_CANVAS_HEIGHT),
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.assistant_canvas.pack(fill="x", expand=True)
        self._track(self.assistant_canvas, "card_plain")
        self._assistant_bold_font = tkfont.Font(
            family=FONT, size=10, weight="bold"
        )
        self._assistant_regular_font = tkfont.Font(family=FONT, size=10)
        self._assistant_tip = ASSISTANT_TIPS["greeting"]
        self.assistant_canvas.bind("<Configure>", self._on_assistant_configure)
        self.assistant_canvas.bind("<Button-1>", self._on_assistant_clicked)
        self._tooltips.append(
            _Tooltip(
                self.assistant_canvas,
                self,
                f"Click {ASSISTANT_NAME} for another tip",
            )
        )

        table_frame.pack(fill="both", expand=True, pady=(px(10), px(10)))

        self.clear_button = ttk.Button(
            actions,
            text="Clear all",
            style="Danger.TButton",
            command=self._clear_all,
            cursor="hand2",
        )
        self.clear_button.pack(side="right")

        self.remove_button = ttk.Button(
            actions,
            text="Remove selected",
            style="Secondary.TButton",
            command=self._remove_selected,
            cursor="hand2",
        )
        self.remove_button.pack(side="right", padx=(0, px(8)))

        self.edit_button = ttk.Button(
            actions,
            text="Edit selected",
            style="Secondary.TButton",
            command=self._start_edit,
            cursor="hand2",
        )
        self.edit_button.pack(side="right", padx=(0, px(8)))

        # Shown only while a subject is being edited (hidden via pack_forget).
        self.cancel_edit_button = ttk.Button(
            actions,
            text="Cancel edit",
            style="Secondary.TButton",
            command=self._cancel_edit,
            cursor="hand2",
        )

        self.undo_button = ttk.Button(
            actions,
            text="Undo",
            style="Secondary.TButton",
            command=self._undo,
            cursor="hand2",
        )
        self.undo_button.pack(side="right", padx=(0, px(8)))

    def _build_result_card(self, parent: tk.Misc) -> None:
        px = self.px
        card = self._frame(parent, "result")
        card.grid(row=0, column=0, sticky="ew")

        inner = self._frame(card, "result")
        inner.pack(fill="x", padx=px(18), pady=px(10))

        top = self._frame(inner, "result")
        top.pack(fill="x")
        self._label(
            top,
            "result_caption",
            "PREDICTED SEMESTER GPA",
            (FONT, 8, "bold"),
        ).pack(side="left")
        self._label(top, "result_caption", "4.00 scale", (FONT, 8)).pack(
            side="right"
        )

        gpa_row = self._frame(inner, "result")
        gpa_row.pack(fill="x", pady=(0, px(4)))
        self.gpa_value_label = self._label(
            gpa_row, "result_value", "\u2014", (FONT, 34, "bold")
        )
        self.gpa_value_label.pack(side="left")
        self._label(gpa_row, "result_caption", "/ 4.00", (FONT, 11)).pack(
            side="left", anchor="s", padx=(px(8), 0), pady=(0, px(7))
        )

        # A slim 0-4.00 meter under the number. It eases to the new value
        # whenever the predicted GPA changes and is repainted with the theme.
        self.gpa_meter = self._track(
            tk.Canvas(
                inner, height=px(7), highlightthickness=0, bd=0, takefocus=0
            ),
            "result",
        )
        self.gpa_meter.pack(fill="x", pady=(0, px(7)))
        self.gpa_meter.bind("<Configure>", self._on_meter_configure)

        divider = self._track(tk.Frame(inner, height=1, bd=0), "divider")
        divider.pack(fill="x", pady=(0, px(6)))

        stats = self._frame(inner, "result")
        stats.pack(fill="x")
        stats.columnconfigure(0, weight=1)
        stats.columnconfigure(1, weight=1)

        self._label(
            stats, "result_caption", "TOTAL ECTS", (FONT, 8, "bold")
        ).grid(row=0, column=0, sticky="w")
        self.total_credits_label = self._label(
            stats, "result_value", "\u2014", (FONT, 12, "bold")
        )
        self.total_credits_label.grid(row=1, column=0, sticky="w", pady=(1, 0))

        self._label(
            stats, "result_caption", "QUALITY POINTS", (FONT, 8, "bold")
        ).grid(row=0, column=1, sticky="w")
        self.total_points_label = self._label(
            stats, "result_value", "\u2014", (FONT, 12, "bold")
        )
        self.total_points_label.grid(row=1, column=1, sticky="w", pady=(1, 0))

        # Copy / export actions live on the result panel they export.
        export_row = self._frame(inner, "result")
        export_row.pack(fill="x", pady=(px(7), 0))
        self.copy_button = ttk.Button(
            export_row,
            text="Copy summary",
            style="Result.TButton",
            command=self._copy_summary,
            cursor="hand2",
        )
        self.copy_button.pack(side="left")
        self._tooltips.append(
            _Tooltip(
                self.copy_button,
                self,
                "Copy this semester's subjects and GPA as text",
            )
        )
        self.export_button = ttk.Button(
            export_row,
            text="Export CSV",
            style="Result.TButton",
            command=self._export_csv,
            cursor="hand2",
        )
        self.export_button.pack(side="left", padx=(px(5), 0))
        self._tooltips.append(
            _Tooltip(
                self.export_button,
                self,
                "Save this semester's subjects and grades as a CSV file",
            )
        )
        self.import_button = ttk.Button(
            export_row,
            text="Import CSV",
            style="Result.TButton",
            command=self._import_csv,
            cursor="hand2",
        )
        self.import_button.pack(side="left", padx=(px(5), 0))
        self._tooltips.append(
            _Tooltip(
                self.import_button,
                self,
                "Load subjects and grades from a CSV file into this semester",
            )
        )
        self.export_all_button = ttk.Button(
            export_row,
            text="Export all",
            style="Result.TButton",
            command=self._export_all_csv,
            cursor="hand2",
        )
        self.export_all_button.pack(side="left", padx=(px(5), 0))
        self._tooltips.append(
            _Tooltip(
                self.export_all_button,
                self,
                "Save every semester and its subjects as one CSV file",
            )
        )

        divider2 = self._track(tk.Frame(inner, height=1, bd=0), "divider")
        divider2.pack(fill="x", pady=(px(7), px(5)))

        # Cumulative GPA: every saved semester is combined automatically
        # (CGPA = sum of quality points / sum of ECTS). With only one
        # semester there is nothing to combine yet.
        cumulative_top = self._frame(inner, "result")
        cumulative_top.pack(fill="x")
        self.cgpa_caption_label = self._label(
            cumulative_top,
            "result_caption",
            "CUMULATIVE GPA",
            (FONT, 8, "bold"),
        )
        self.cgpa_caption_label.pack(side="left")
        self.cgpa_value_label = self._label(
            cumulative_top, "result_value", "\u2014", (FONT, 12, "bold")
        )
        self.cgpa_value_label.pack(side="right")

        self.cgpa_note_label = self._label(
            inner,
            "result_caption",
            CGPA_HINT_NO_SEMESTER,
            (FONT, 8),
            anchor="w",
            justify="left",
            wraplength=px(320),
        )
        self.cgpa_note_label.pack(fill="x", pady=(px(3), 0))

    def _build_scale_card(self, parent: tk.Misc) -> None:
        px = self.px
        card = self._make_card(parent)
        card.grid(row=1, column=0, sticky="nsew", pady=(px(14), 0))

        inner = self._frame(card, "card_plain")
        inner.pack(fill="both", expand=True, padx=px(16), pady=px(10))

        header = self._frame(inner, "card_plain")
        header.pack(fill="x", pady=(0, px(7)))
        tabs = self._frame(header, "card_plain")
        tabs.pack(side="left")
        self.scale_tab_button = ttk.Radiobutton(
            tabs,
            text="Grading scale",
            value=PLANNER_SCALE,
            variable=self.planner_tab_var,
            style="Mode.Toolbutton",
            command=self._on_planner_tab_changed,
            cursor="hand2",
        )
        self.scale_tab_button.pack(side="left")
        self.target_tab_button = ttk.Radiobutton(
            tabs,
            text="Target GPA",
            value=PLANNER_TARGET,
            variable=self.planner_tab_var,
            style="Mode.Toolbutton",
            command=self._on_planner_tab_changed,
            cursor="hand2",
        )
        self.target_tab_button.pack(side="left", padx=(px(3), 0))
        self.planner_note_label = self._label(
            header, "muted", "4.00 = highest", (FONT, 8)
        )
        self.planner_note_label.pack(side="right", pady=(px(2), 0))

        self.scale_body = self._frame(inner, "card_plain")
        self.scale_body.pack(fill="both", expand=True)

        table_frame = self._frame(self.scale_body, "card_plain")
        table_frame.pack(fill="both", expand=True)
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        columns = ("score", "grade", "coefficient", "ects")
        self.scale_tree = ttk.Treeview(
            table_frame,
            columns=columns,
            show="headings",
            selectmode="none",
            height=len(GRADE_OPTIONS),
            takefocus=0,
            style="Scale.Treeview",
        )
        scale_columns = (
            ("score", "Score", 88, "center"),
            ("grade", "Grade", 58, "center"),
            ("coefficient", "Coefficient", 90, "center"),
            ("ects", "ECTS Grade", 90, "center"),
        )
        for column, heading, width, anchor in scale_columns:
            self.scale_tree.heading(column, text=heading, anchor="center")
            self.scale_tree.column(
                column,
                width=px(width),
                minwidth=px(width),
                stretch=True,
                anchor=anchor,
            )

        for band in GRADE_OPTIONS:
            score_text = (
                "No score" if band is NA_GRADE_BAND else band.score_label
            )
            self.scale_tree.insert(
                "",
                "end",
                iid=band.grade,
                values=(
                    score_text,
                    band.grade,
                    f"{band.coefficient:.1f}",
                    band.ects_grade,
                ),
                tags=(),
            )
        self.scale_tree.grid(row=0, column=0, sticky="nsew")

        self._label(
            self.scale_body,
            "muted",
            "GPA = quality points \u00f7 ECTS. 0-ECTS subjects don't count.\n"
            "Use the ECTS value of each course, never local credit hours.\n"
            "A decimal score between two bands uses the lower band.\n"
            "NA (not assessed) counts exactly like FF.",
            (FONT, 8),
            justify="left",
            wraplength=px(340),
        ).pack(anchor="w", pady=(px(5), 0))

        # Second tab: plan the average needed in the ECTS still to be graded.
        # The content sits on a canvas so that, on short screens, the planner
        # scrolls instead of clipping its bottom rows.
        self.target_body = self._frame(inner, "card_plain")
        self.target_canvas = self._track(
            tk.Canvas(
                self.target_body,
                highlightthickness=0,
                bd=0,
                takefocus=0,
            ),
            "card_plain",
        )
        self.target_scrollbar = ttk.Scrollbar(
            self.target_body,
            orient="vertical",
            command=self.target_canvas.yview,
        )
        self.target_canvas.configure(yscrollcommand=self.target_scrollbar.set)
        self.target_content = self._frame(self.target_canvas, "card_plain")
        self._target_window = self.target_canvas.create_window(
            (0, 0), window=self.target_content, anchor="nw"
        )
        self.target_canvas.pack(side="left", fill="both", expand=True)
        self.target_canvas.bind("<Configure>", self._on_target_canvas_configure)
        self.target_content.bind(
            "<Configure>", self._on_target_content_configure
        )

        fields = self._frame(self.target_content, "card_plain")
        fields.pack(fill="x", pady=(px(2), 0))
        fields.columnconfigure(0, weight=1, uniform="target")
        fields.columnconfigure(1, weight=1, uniform="target")
        self.target_gpa_label = self._label(
            fields, "muted", "TARGET GPA (0.00\u20134.00)", (FONT, 8, "bold")
        )
        self.target_gpa_label.grid(row=0, column=0, sticky="w", padx=(0, px(8)))
        self.target_remaining_ects_label = self._label(
            fields, "muted", "ECTS LEFT TO GRADE", (FONT, 8, "bold")
        )
        self.target_remaining_ects_label.grid(
            row=0, column=1, sticky="w", padx=(px(8), 0)
        )
        self.target_gpa_entry = ttk.Entry(
            fields,
            textvariable=self.target_gpa_var,
            width=8,
            font=(FONT, 10),
            style="TEntry",
        )
        self.target_gpa_entry.grid(
            row=1, column=0, sticky="ew", padx=(0, px(8)), pady=(px(3), 0)
        )
        self.target_remaining_ects_entry = ttk.Entry(
            fields,
            textvariable=self.target_remaining_ects_var,
            width=8,
            font=(FONT, 10),
            style="TEntry",
        )
        self.target_remaining_ects_entry.grid(
            row=1, column=1, sticky="ew", padx=(px(8), 0), pady=(px(3), 0)
        )
        self._tooltips.extend(
            (
                _Tooltip(
                    self.target_gpa_entry,
                    self,
                    "The GPA you are aiming for, between 0.00 and 4.00",
                ),
                _Tooltip(
                    self.target_remaining_ects_entry,
                    self,
                    "ECTS of courses you have not graded yet",
                ),
            )
        )

        # One-click target choices: a chip fills the target box, and the chip
        # matching a typed target lights up too.
        picks = self._frame(self.target_content, "card_plain")
        picks.pack(fill="x", pady=(px(6), 0))
        self._label(picks, "muted", "TRY", (FONT, 8, "bold")).pack(
            side="left", padx=(0, px(6))
        )
        self.target_quick_buttons: list[ttk.Radiobutton] = []
        for value in TARGET_QUICK_PICKS:
            chip = ttk.Radiobutton(
                picks,
                text=value,
                value=value,
                variable=self.target_gpa_var,
                style="Chip.Toolbutton",
                cursor="hand2",
            )
            chip.pack(side="left", padx=(0, px(4)))
            self.target_quick_buttons.append(chip)
        self.target_clear_button = ttk.Button(
            picks,
            text="Clear",
            style="Link.TButton",
            command=self._clear_target_plan,
            cursor="hand2",
            state="disabled",
        )
        self.target_clear_button.pack(side="right")

        # Result tile: the big answer above one plain sentence. The soft tint
        # makes it read as a result rather than another input.
        self.target_semester_panel = self._track(
            tk.Frame(self.target_content, highlightthickness=1, bd=0),
            "plan_panel",
        )
        self.target_semester_panel.pack(fill="x", pady=(px(8), 0))
        semester_top = self._frame(self.target_semester_panel, "plan_panel")
        semester_top.pack(fill="x", padx=px(10), pady=(px(7), 0))
        self._label(
            semester_top,
            "plan_panel_caption",
            "THIS SEMESTER",
            (FONT, 8, "bold"),
        ).pack(side="left")
        self.target_semester_status_label = self._label(
            semester_top, "plan_status", "", (FONT, 8, "bold")
        )
        self.target_semester_status_label.pack(side="right")
        hero_row = self._frame(self.target_semester_panel, "plan_panel")
        hero_row.pack(fill="x", padx=px(10), pady=(px(1), 0))
        self.target_semester_hero_label = self._label(
            hero_row, "plan_hero", "\u2014", (FONT, 22, "bold")
        )
        self.target_semester_hero_label.pack(side="left")
        self.target_semester_hero_caption_label = self._label(
            hero_row,
            "plan_hero_caption",
            "",
            (FONT, 9, "bold"),
            anchor="w",
        )
        self.target_semester_hero_caption_label.pack(
            side="left", anchor="s", padx=(px(8), 0), pady=(0, px(5))
        )
        self.target_semester_plan_label = self._label(
            self.target_semester_panel,
            "plan_detail",
            TARGET_TILE_EMPTY,
            (FONT, 9),
            anchor="w",
            justify="left",
            wraplength=px(300),
        )
        self.target_semester_plan_label.pack(
            fill="x", padx=px(10), pady=(px(1), px(8))
        )

        # CGPA plan: only shown once at least one other semester exists.
        self.target_cgpa_panel = self._track(
            tk.Frame(self.target_content, highlightthickness=1, bd=0),
            "plan_panel",
        )
        cgpa_top = self._frame(self.target_cgpa_panel, "plan_panel")
        cgpa_top.pack(fill="x", padx=px(10), pady=(px(6), 0))
        self.target_cgpa_caption_label = self._label(
            cgpa_top,
            "plan_panel_caption",
            "ALL SEMESTERS \u00b7 CGPA",
            (FONT, 8, "bold"),
        )
        self.target_cgpa_caption_label.pack(side="left")
        self.target_cgpa_status_label = self._label(
            cgpa_top, "plan_status", "", (FONT, 8, "bold")
        )
        self.target_cgpa_status_label.pack(side="right")
        self.target_cgpa_plan_label = self._label(
            self.target_cgpa_panel,
            "plan_detail",
            "\u2014",
            (FONT, 9),
            anchor="w",
            justify="left",
            wraplength=px(300),
        )
        self.target_cgpa_plan_label.pack(
            fill="x", padx=px(10), pady=(px(1), px(7))
        )

        self.target_plan_hint_label = self._label(
            self.target_content,
            "muted",
            TARGET_HINT_DEFAULT,
            (FONT, 8),
            anchor="w",
            justify="left",
            wraplength=px(320),
        )
        self.target_plan_hint_label.pack(fill="x", pady=(px(7), 0))

        # Let the mouse wheel scroll the planner whenever the cursor is over
        # any of its widgets (the canvas alone never sees child events).
        self._bind_target_wheel(self.target_body)

    def _bind_target_wheel(self, widget: tk.Misc) -> None:
        widget.bind("<MouseWheel>", self._on_target_mousewheel)
        widget.bind("<Button-4>", self._on_target_mousewheel)
        widget.bind("<Button-5>", self._on_target_mousewheel)
        for child in widget.winfo_children():
            self._bind_target_wheel(child)

    def _on_target_canvas_configure(self, event: tk.Event) -> None:
        self.target_canvas.itemconfigure(self._target_window, width=event.width)
        self._sync_target_scrollbar()

    def _on_target_content_configure(self, _event: tk.Event) -> None:
        self.target_canvas.configure(scrollregion=self.target_canvas.bbox("all"))
        self._sync_target_scrollbar()

    def _sync_target_scrollbar(self) -> None:
        """Show the planner scrollbar only while the content overflows."""
        if not hasattr(self, "target_scrollbar"):
            return
        canvas_height = self.target_canvas.winfo_height()
        # Ignore a pixel or two of rounding so a scrollbar never appears just
        # to reveal a sliver of empty padding.
        needs_bar = self.target_content.winfo_reqheight() > canvas_height + 4
        shown = self.target_scrollbar.winfo_manager() == "pack"
        if needs_bar and not shown:
            self.target_scrollbar.pack(
                side="right",
                fill="y",
                before=self.target_canvas,
            )
        elif not needs_bar and shown:
            self.target_scrollbar.pack_forget()
            self.target_canvas.yview_moveto(0.0)

    def _on_target_mousewheel(self, event: tk.Event) -> str | None:
        if self.target_scrollbar.winfo_manager() != "pack":
            return None
        delta = getattr(event, "delta", 0)
        if getattr(event, "num", None) == 4:
            delta = 120
        elif getattr(event, "num", None) == 5:
            delta = -120
        if delta:
            steps = -int(delta / 120) if abs(delta) >= 120 else (-1 if delta > 0 else 1)
            self.target_canvas.yview_scroll(steps, "units")
        return "break"

    def _build_welcome(self) -> None:
        """First-run welcome screen shown over the calculator once."""
        px = self.px
        welcome = self._frame(self, "window")
        self.welcome_frame = welcome

        # A compact burgundy brand band ties the welcome screen to the app.
        band = self._frame(welcome, "header", height=px(76))
        band.pack(fill="x")
        band.pack_propagate(False)
        band_inner = self._frame(band, "header")
        band_inner.pack(fill="both", expand=True, padx=px(24))

        logo = self._track(
            tk.Canvas(
                band_inner,
                width=px(48),
                height=px(48),
                highlightthickness=0,
                bd=0,
            ),
            "header",
        )
        logo.pack(side="left", pady=px(14))
        self._draw_logo(logo, px(48))

        brand = self._frame(band_inner, "header")
        brand.pack(side="left", padx=(px(12), 0))
        self._label(
            brand, "on_header", APP_EYEBROW, (FONT, 8, "bold")
        ).pack(anchor="w")
        self._label(
            brand, "header_title", APP_NAME, (FONT, 16, "bold")
        ).pack(anchor="w")

        band_right = self._frame(band_inner, "header")
        band_right.pack(side="right")
        self._label(
            band_right, "on_header", APP_CREDIT, (FONT, 8, "bold")
        ).pack(side="left", padx=(0, px(18)))
        self._label(band_right, "on_header", "Theme", (FONT, 9)).pack(
            side="left", padx=(0, px(8))
        )
        self.welcome_theme_light_button = ttk.Radiobutton(
            band_right,
            text="Light",
            value=THEME_LIGHT,
            variable=self.theme_var,
            style="HeaderSeg.Toolbutton",
            command=self._on_theme_changed,
            cursor="hand2",
        )
        self.welcome_theme_light_button.pack(side="left")
        self.welcome_theme_dark_button = ttk.Radiobutton(
            band_right,
            text="Dark",
            value=THEME_DARK,
            variable=self.theme_var,
            style="HeaderSeg.Toolbutton",
            command=self._on_theme_changed,
            cursor="hand2",
        )
        self.welcome_theme_dark_button.pack(side="left", padx=(px(3), 0))

        content = self._frame(welcome, "window")
        content.pack(fill="both", expand=True, padx=px(40), pady=px(20))
        content.rowconfigure(0, weight=1)
        content.rowconfigure(1, weight=0)
        content.rowconfigure(2, weight=1)
        content.columnconfigure(0, weight=5, uniform="welcome")
        content.columnconfigure(1, weight=4, uniform="welcome")

        left = self._frame(content, "window")
        left.grid(row=1, column=0, sticky="nsew", padx=(0, px(30)))

        self._label(
            left, "window_accent", "WELCOME", (FONT, 9, "bold")
        ).pack(anchor="w")
        self._label(
            left,
            "window_title",
            "Start your first semester\nwith confidence.",
            (FONT, 24, "bold"),
            justify="left",
        ).pack(anchor="w", pady=(px(4), px(10)))
        self._label(
            left,
            "window_muted",
            "This calculator turns your predicted grades or scores into a "
            "semester GPA, and remembers every semester you add so your "
            "cumulative GPA is always up to date.",
            (FONT, 10),
            justify="left",
            wraplength=px(470),
        ).pack(anchor="w")

        steps = self._frame(left, "window")
        steps.pack(anchor="w", fill="x", pady=(px(16), 0))
        step_rows = (
            (
                "1",
                "Add your subjects",
                "Pick a grade or type a score, enter the course's ECTS value, "
                "and see the quality points instantly.",
            ),
            (
                "2",
                "Watch your GPA update live",
                "Your semester GPA and cumulative GPA recalculate after every "
                "change.",
            ),
            (
                "3",
                "Start the next semester",
                "Click New semester when you are done. Earlier semesters stay "
                "saved and count toward your CGPA.",
            ),
        )
        for number, heading, body in step_rows:
            row = self._frame(steps, "window")
            row.pack(fill="x", anchor="w", pady=(0, px(10)))
            self._label(
                row, "window_accent", number, (FONT, 12, "bold"), width=2, anchor="w"
            ).pack(side="left", anchor="n")
            text_col = self._frame(row, "window")
            text_col.pack(side="left", fill="x", expand=True)
            self._label(
                text_col, "window_title", heading, (FONT, 10, "bold")
            ).pack(anchor="w")
            self._label(
                text_col,
                "window_muted",
                body,
                (FONT, 9),
                justify="left",
                wraplength=px(430),
            ).pack(anchor="w", pady=(px(1), 0))

        self.welcome_notice_label = self._label(
            left,
            "window_danger",
            ECTS_NOTICE_TEXT,
            (FONT, 9, "bold"),
            anchor="w",
            justify="left",
            wraplength=px(470),
        )
        self.welcome_notice_label.pack(anchor="w", pady=(px(2), 0))

        self.welcome_start_button = ttk.Button(
            left,
            text=f"Start with my {self.semesters[0].name}",
            style="Accent.TButton",
            command=self._finish_welcome,
            cursor="hand2",
        )
        self.welcome_start_button.pack(anchor="w", pady=(px(10), px(6)))
        self._label(
            left,
            "window_muted",
            "Press Enter to begin  \u00b7  Everything is saved on this PC.",
            (FONT, 8),
        ).pack(anchor="w")

        # A non-interactive preview of the main interface ("starter" card).
        card = self._make_card(content)
        card.grid(row=1, column=1, sticky="new")
        inner = self._frame(card, "card_plain")
        inner.pack(fill="both", expand=True, padx=px(20), pady=px(18))

        preview_top = self._frame(inner, "card_plain")
        preview_top.pack(fill="x")
        self._label(
            preview_top,
            "badge",
            "STARTER PREVIEW",
            (FONT, 8, "bold"),
            padx=px(9),
            pady=px(4),
        ).pack(side="left")
        self._label(preview_top, "muted", "Illustrative data", (FONT, 8)).pack(
            side="right"
        )

        self._label(
            inner, "title", "Your semester at a glance", (FONT, 13, "bold")
        ).pack(anchor="w", pady=(px(10), 0))
        gpa_row = self._frame(inner, "card_plain")
        gpa_row.pack(fill="x", pady=(px(2), 0))
        self.welcome_preview_value_label = self._label(
            gpa_row, "title", f"{WELCOME_PREVIEW_GPA:.2f}", (FONT, 30, "bold")
        )
        self.welcome_preview_value_label.pack(side="left")
        self._label(gpa_row, "muted", "/ 4.00", (FONT, 10)).pack(
            side="left", anchor="s", padx=(px(8), 0), pady=(0, px(8))
        )
        self._label(
            inner,
            "accent_text",
            "CUMULATIVE GPA  \u00b7  3 SEMESTERS",
            (FONT, 8, "bold"),
        ).pack(anchor="w")

        divider = self._track(tk.Frame(inner, height=1, bd=0), "divider")
        divider.pack(fill="x", pady=(px(10), px(8)))

        table = self._frame(inner, "card_plain")
        table.pack(fill="x")
        table.columnconfigure(0, weight=1)
        for column, heading in enumerate(("SUBJECT", "GRADE", "ECTS", "PTS")):
            self._label(
                table, "muted", heading, (FONT, 8, "bold")
            ).grid(
                row=0,
                column=column,
                sticky="w" if column == 0 else "e",
                padx=(0, px(8)) if column < 3 else 0,
                pady=(0, px(4)),
            )
        sample_rows = (
            ("Calculus", "BA", "4", "14.00"),
            ("Physics", "AA", "3", "12.00"),
            ("Technical Writing", "BB", "2", "6.00"),
        )
        for row_index, row_values in enumerate(sample_rows, start=1):
            for column, value in enumerate(row_values):
                self._label(
                    table, "title", value, (FONT, 9)
                ).grid(
                    row=row_index,
                    column=column,
                    sticky="w" if column == 0 else "e",
                    padx=(0, px(8)) if column < 3 else 0,
                    pady=px(2),
                )

        divider2 = self._track(tk.Frame(inner, height=1, bd=0), "divider")
        divider2.pack(fill="x", pady=(px(8), px(6)))
        totals = self._frame(inner, "card_plain")
        totals.pack(fill="x")
        self._label(totals, "title", "TOTAL", (FONT, 9, "bold")).pack(side="left")
        self._label(
            totals, "title", "9 ECTS  \u00b7  32.00 pts", (FONT, 9, "bold")
        ).pack(side="right")

        divider3 = self._track(tk.Frame(inner, height=1, bd=0), "divider")
        divider3.pack(fill="x", pady=(px(10), px(8)))
        self._label(
            inner, "muted", "REMEMBERED SEMESTERS", (FONT, 8, "bold")
        ).pack(anchor="w", pady=(0, px(4)))
        remembered = (
            ("1st Semester", "3.83  \u00b7  30 ECTS"),
            ("2nd Semester", "3.95  \u00b7  30 ECTS"),
            ("3rd Semester", "3.56  \u00b7  in progress"),
        )
        for name, detail in remembered:
            row = self._frame(inner, "card_plain")
            row.pack(fill="x", pady=px(2))
            self._label(row, "title", name, (FONT, 9)).pack(side="left")
            self._label(row, "muted", detail, (FONT, 9)).pack(side="right")

        self._label(
            inner,
            "muted",
            "A preview of the main screen. Your own semesters start empty \u2014 "
            "you will add the first subject.",
            (FONT, 8),
            justify="left",
            wraplength=px(320),
        ).pack(anchor="w", pady=(px(12), 0))

    def _show_welcome(self) -> None:
        self.welcome_start_button.configure(
            text=f"Start with my {self.semesters[0].name}"
        )
        self.welcome_frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.welcome_frame.lift()
        self._welcome_visible = True
        self.welcome_start_button.focus_set()
        # Let the window appear first, then count the preview GPA up.
        self._cancel_animation("welcome_start")
        self._cancel_animation("welcome")
        self.welcome_preview_value_label.configure(
            text=f"{WELCOME_PREVIEW_GPA:.2f}"
        )
        self._anim_jobs["welcome_start"] = self.after(
            WELCOME_ANIMATION_DELAY_MS, self._play_welcome_animation
        )

    def _hide_welcome(self) -> None:
        if self._welcome_visible:
            self._cancel_animation("welcome_start")
            self._cancel_animation("welcome")
            self._anim_targets.pop("welcome", None)
            self.welcome_preview_value_label.configure(
                text=f"{WELCOME_PREVIEW_GPA:.2f}"
            )
            self.welcome_frame.place_forget()
            self._welcome_visible = False

    def _finish_welcome(self, _event: object | None = None) -> str:
        """Dismiss the welcome screen and drop the cursor into the first field."""
        if not self._welcome_visible:
            return "break"
        self._onboarded = True
        self._hide_welcome()
        self._save_session()
        self._update_preview()
        self._update_assistant("welcome_done")
        self.name_entry.focus_set()
        return "break"

    def _on_welcome_return(self, _event: object | None = None) -> str | None:
        if self._welcome_visible:
            return self._finish_welcome()
        return None

    # -- semesters ----------------------------------------------------------

    @property
    def _active_semester(self) -> Semester:
        return self.semesters[self.active_semester_index]

    def _sync_semester_controls(self) -> None:
        """Refresh the switcher's values and show the active semester."""
        names = [semester.name for semester in self.semesters]
        index = self.active_semester_index
        self.semester_combo.configure(values=names)
        if 0 <= index < len(names):
            self.semester_combo.current(index)
            self.semester_var.set(names[index])
        self._update_semester_controls()

    def _update_semester_controls(self) -> None:
        if not hasattr(self, "semester_combo"):
            return
        index = self.active_semester_index
        count = len(self.semesters)
        editing = self._editing_index is not None
        self.prev_semester_button.configure(
            state="normal" if index > 0 and not editing else "disabled"
        )
        self.next_semester_button.configure(
            state="normal" if index < count - 1 and not editing else "disabled"
        )
        self.semester_combo.configure(state="disabled" if editing else "readonly")
        self.new_semester_button.configure(
            state="disabled" if editing else "normal"
        )
        self.rename_semester_button.configure(
            state="disabled" if editing else "normal"
        )
        self.delete_semester_button.configure(
            state="normal" if count > 1 and not editing else "disabled"
        )

    def _on_semester_selected(self, _event: object | None = None) -> None:
        index = self.semester_combo.current()
        if index < 0:
            self._sync_semester_controls()
            return
        self._select_semester(index)

    def _select_semester(self, index: int) -> None:
        """Show a semester by index (used by the switcher and arrows)."""
        if not (0 <= index < len(self.semesters)):
            self._sync_semester_controls()
            return
        if index != self.active_semester_index:
            if self._editing_index is not None:
                self._finish_editing()
            self.active_semester_index = index
            self.courses = self.semesters[index].courses
            self._undo_stack.clear()
            self.name_var.set("")
            self.grade_var.set("")
            self.score_var.set("")
            self.credits_var.set("")
        self._sync_semester_controls()
        self._refresh()
        self._update_preview()
        self._update_action_buttons()
        self.name_entry.focus_set()

    def _previous_semester(self) -> str:
        self._select_semester(self.active_semester_index - 1)
        return "break"

    def _next_semester(self) -> str:
        self._select_semester(self.active_semester_index + 1)
        return "break"

    def _on_previous_semester_key(self, _event: object | None = None) -> str:
        if self._welcome_visible or self._editing_index is not None:
            return "break"
        return self._previous_semester()

    def _on_next_semester_key(self, _event: object | None = None) -> str:
        if self._welcome_visible or self._editing_index is not None:
            return "break"
        return self._next_semester()

    def _on_new_semester_key(self, _event: object | None = None) -> str:
        if self._welcome_visible or self._editing_index is not None:
            return "break"
        return self._new_semester()

    def _new_semester(self) -> str:
        """Keep the current semester and start a fresh one after it."""
        if self._editing_index is not None:
            return "break"
        if not self.courses:
            self._set_feedback(
                f"Add a subject to {self._active_semester.name} first \u2014 "
                "then you can start the next semester.",
                error=True,
            )
            self.name_entry.focus_set()
            return "break"

        name = next_default_semester_name(
            semester.name for semester in self.semesters
        )
        self.semesters.append(Semester(name))
        self.active_semester_index = len(self.semesters) - 1
        self.courses = self.semesters[-1].courses
        self._undo_stack.clear()
        self._onboarded = True
        self._hide_welcome()
        self.name_var.set("")
        self.grade_var.set("")
        self.score_var.set("")
        self.credits_var.set("")
        self._sync_semester_controls()
        self._refresh("new_semester")
        self._update_preview()
        self._update_action_buttons()
        self._set_feedback(
            f"Started {name}. Add your first subject below.", "accent"
        )
        self.name_entry.focus_set()
        return "break"

    def _rename_semester(self) -> str:
        if self._editing_index is not None:
            return "break"
        semester = self._active_semester
        raw = simpledialog.askstring(
            "Rename semester",
            "Semester name:",
            initialvalue=semester.name,
            parent=self,
        )
        if raw is None:
            return "break"
        if not raw.strip():
            self._set_feedback("Semester name cannot be empty.", error=True)
            return "break"
        try:
            name = normalise_semester_name(raw, semester.name)
        except InputError as exc:
            self._set_feedback(str(exc), error=True)
            return "break"
        duplicate = any(
            index != self.active_semester_index
            and other.name.casefold() == name.casefold()
            for index, other in enumerate(self.semesters)
        )
        if duplicate:
            self._set_feedback(
                f"Another semester is already called \u201c{name}\u201d.",
                error=True,
            )
            return "break"
        semester.name = name
        self._sync_semester_controls()
        self._set_feedback(f"Renamed semester to {name}.", "accent")
        self._update_assistant("semester_renamed")
        self.name_entry.focus_set()
        return "break"

    def _delete_semester(self) -> str:
        if self._editing_index is not None or len(self.semesters) <= 1:
            return "break"
        index = self.active_semester_index
        semester = self.semesters[index]
        count = len(semester.courses)
        subject_word = "subject" if count == 1 else "subjects"
        detail = f" and its {count} {subject_word}" if count else ""
        if not messagebox.askyesno(
            "Delete semester",
            f"Delete \u201c{semester.name}\u201d{detail}?\nThis cannot be undone.",
            parent=self,
        ):
            self._update_assistant("semester_delete_cancelled")
            return "break"
        del self.semesters[index]
        self.active_semester_index = max(0, min(index, len(self.semesters) - 1))
        self.courses = self.semesters[self.active_semester_index].courses
        self._undo_stack.clear()
        self.name_var.set("")
        self.grade_var.set("")
        self.score_var.set("")
        self.credits_var.set("")
        self._sync_semester_controls()
        self._refresh("semester_deleted")
        self._update_preview()
        self._update_action_buttons()
        self._set_feedback(f"Deleted {semester.name}.", "accent")
        self.name_entry.focus_set()
        return "break"

    def _bind_events(self) -> None:
        self.grade_var.trace_add("write", self._update_preview)
        self.score_var.trace_add("write", self._update_preview)
        self.name_var.trace_add("write", self._on_other_field_changed)
        self.credits_var.trace_add("write", self._on_other_field_changed)
        self.target_gpa_var.trace_add("write", self._on_target_field_changed)
        self.target_remaining_ects_var.trace_add(
            "write", self._on_target_field_changed
        )

        for widget in (
            self.name_entry,
            self.grade_combo,
            self.score_entry,
            self.credits_entry,
        ):
            widget.bind("<Return>", self._add_course)
            widget.bind("<KP_Enter>", self._add_course)

        # The trace above already updates the preview; binding the selection
        # event as well keeps the preview reliable on every Tk build.
        self.grade_combo.bind("<<ComboboxSelected>>", self._update_preview)

        # Picking a catalog course fills the subject name and ECTS; typing
        # filters the list live while it is open. Arrow keys move through the
        # open list, Enter picks the highlighted course and Esc closes it.
        self.course_combo.bind("<<ComboboxSelected>>", self._on_course_chosen)
        self.course_combo.bind("<KeyRelease>", self._on_course_typed)
        self.course_combo.bind("<Down>", self._on_course_down)
        self.course_combo.bind("<Up>", self._on_course_up)
        # These replace the plain _add_course Enter bindings made above: when
        # the list is open, Enter picks the highlighted course first.
        self.course_combo.bind("<Return>", self._on_course_return)
        self.course_combo.bind("<KP_Enter>", self._on_course_return)
        self.course_combo.bind("<Escape>", self._on_course_escape)
        self.course_combo.bind("<FocusOut>", self._on_course_focus_out, add="+")

        self.course_tree.bind("<<TreeviewSelect>>", self._on_course_selected)
        self.course_tree.bind("<Delete>", self._on_delete_key)
        self.course_tree.bind("<Double-1>", self._on_course_double_click)

        # Window-wide shortcuts: Ctrl+Z undoes the last removal, Esc cancels
        # an edit in progress, Alt+Left/Right change semester and Ctrl+N
        # starts a new one.
        self.bind("<Control-z>", self._on_undo_key)
        self.bind("<Control-Z>", self._on_undo_key)
        self.bind("<Escape>", self._on_escape_key)
        self.bind("<Return>", self._on_welcome_return)
        self.bind("<Alt-Left>", self._on_previous_semester_key)
        self.bind("<Alt-Right>", self._on_next_semester_key)
        self.bind("<Control-n>", self._on_new_semester_key)
        self.bind("<Control-N>", self._on_new_semester_key)
        self.bind("<Unmap>", self._on_window_unmap, add="+")
        self.bind("<Map>", self._on_window_mapped, add="+")

    # -- course catalog dropdown -------------------------------------------

    def _widen_course_dropdown(self) -> None:
        """Let the course list popdown open wide enough for the longest name.

        Tk sizes the popdown to the width of the combobox itself, which would
        cut off course names like "MSN306 - Instrumental Methods ...". The
        list window is resized as soon as it opens, bounded by the screen edge.
        """
        try:
            popdown = str(
                self.tk.call("ttk::combobox::PopdownWindow", self.course_combo)
            )
            # On Windows, Tk normally closes the list whenever focus leaves
            # the listbox. We move focus back to the entry so typing keeps
            # working, so only close it when focus really goes elsewhere.
            focus_script = (
                "set lb %W\n"
                "set cb [ttk::combobox::LBMaster $lb]\n"
                "if {[focus] ne $cb} { ttk::combobox::LBCancel $lb }"
            )
            self.tk.call("bind", "ComboboxListbox", "<FocusOut>", focus_script)
            command = self.register(self._on_course_popdown_mapped)
            # The frame is in the list window's bind tags, so its <Map>
            # binding runs after Tk's own "focus the list" step and can hand
            # the keyboard back to the entry. Binding the toplevel too covers
            # the window's first map.
            for tag in (popdown, f"{popdown}.f"):
                self.tk.call("bind", tag, "<Map>", f"{command} %W")
        except tk.TclError:  # pragma: no cover - depends on the Tk build
            pass

    def _on_course_popdown_mapped(self, _event: object = None) -> None:
        """Prepare the freshly opened course list for typing."""
        try:
            popdown = self._course_popdown()
            if str(self.tk.call("wm", "state", popdown)) != "normal":
                return
        except tk.TclError:
            return
        self._resize_course_popdown()
        if not self._course_typing:
            # The box still holds a previous pick (or an edit): select it so
            # the first key typed replaces it and searches for a new course.
            try:
                self.course_combo.selection_range(0, "end")
                self.course_combo.icursor("end")
            except tk.TclError:  # pragma: no cover - depends on the Tk build
                pass

    def _resize_course_popdown(self, _event: object = None) -> None:
        """Widen an open course list and keep keyboard focus in the entry.

        Keeping focus in the combobox (instead of Tk's default of moving it to
        the list) is what lets the user keep typing while the list stays open.
        """
        try:
            popdown = str(
                self.tk.call("ttk::combobox::PopdownWindow", self.course_combo)
            )
            if not int(self.tk.call("winfo", "exists", popdown)):
                return
            if str(self.tk.call("wm", "state", popdown)) != "normal":
                return
            self._course_live_filter = True
            if str(self.tk.call("focus")) != str(self.course_combo):
                self.tk.call("focus", "-force", self.course_combo)
            choices = [str(choice) for choice in self.course_combo.cget("values")]
            if not choices:
                return
            font = tkfont.Font(root=self, font=(FONT, 10))
            needed = max(font.measure(choice) for choice in choices) + 48
            x = int(self.tk.call("winfo", "rootx", popdown))
            y = int(self.tk.call("winfo", "rooty", popdown))
            width = int(self.tk.call("winfo", "width", popdown))
            height = int(self.tk.call("winfo", "height", popdown))
            combo_width = max(1, int(self.course_combo.winfo_width()))
            room = self.winfo_screenwidth() - x - 24
            target = max(combo_width, min(needed, room))
            if target > width:
                self.tk.call(
                    "wm", "geometry", popdown, f"{target}x{height}+{x}+{y}"
                )
        except tk.TclError:  # pragma: no cover - depends on the Tk build
            pass

    def _course_popdown(self) -> str:
        return str(self.tk.call("ttk::combobox::PopdownWindow", self.course_combo))

    def _course_popdown_visible(self) -> bool:
        """True while the course list is posted on screen."""
        try:
            popdown = self._course_popdown()
            if not int(self.tk.call("winfo", "exists", popdown)):
                return False
            return str(self.tk.call("wm", "state", popdown)) == "normal"
        except tk.TclError:
            return False

    def _unpost_course_dropdown(self) -> None:
        """Close the course list if it is open (safe to call at any time)."""
        try:
            self.tk.call("ttk::combobox::Unpost", self.course_combo)
        except tk.TclError:
            pass

    def _on_course_dropdown(self) -> None:
        """Refresh the course list before it drops down.

        After typing, only courses matching the words typed are listed; after
        a pick or on an untouched field the whole catalog is shown.
        """
        query = self.name_var.get() if getattr(self, "_course_typing", False) else ""
        matches = course_catalog_matches(self.course_catalog, query)
        self.course_combo.configure(
            values=[course.choice for course in matches]
        )

    def _refresh_course_dropdown(self) -> None:
        """Re-filter and resize the open list while the user keeps typing."""
        if not getattr(self, "_course_live_filter", False):
            return
        try:
            query = (
                self.name_var.get()
                if getattr(self, "_course_typing", False)
                else ""
            )
            matches = course_catalog_matches(self.course_catalog, query)
            if not matches:
                # No match yet: hide the list, but remember that the user is
                # typing live so Backspace can bring it straight back.
                self._unpost_course_dropdown()
                return
            self.course_combo.configure(
                values=[course.choice for course in matches]
            )
            self.tk.call("ttk::combobox::Post", self.course_combo)
            self._resize_course_popdown()
        except tk.TclError:  # pragma: no cover - depends on the Tk build
            pass

    _COURSE_MODIFIER_KEYS = frozenset(
        {
            "Shift_L",
            "Shift_R",
            "Control_L",
            "Control_R",
            "Alt_L",
            "Alt_R",
            "Meta_L",
            "Meta_R",
            "Super_L",
            "Super_R",
            "Caps_Lock",
            "Num_Lock",
            "Scroll_Lock",
        }
    )

    def _on_course_typed(self, event: object | None = None) -> None:
        """Remember typed text and keep the open course list in step with it."""
        keysym = getattr(event, "keysym", "") or ""
        if keysym in (
            "Up",
            "Down",
            "Return",
            "KP_Enter",
            "Escape",
            "Tab",
            "ISO_Left_Tab",
        ) or keysym in self._COURSE_MODIFIER_KEYS:
            return
        self._course_typing = True
        self._refresh_course_dropdown()

    def _on_course_down(self, _event: object | None = None) -> str | None:
        """Move down the open list, or open it when it is closed."""
        if self._course_popdown_visible():
            self._move_course_selection(1)
            return "break"
        return None

    def _on_course_up(self, _event: object | None = None) -> str | None:
        """Move up the open course list."""
        if self._course_popdown_visible():
            self._move_course_selection(-1)
            return "break"
        return None

    def _move_course_selection(self, step: int) -> None:
        """Highlight the previous/next course in the open list."""
        try:
            listbox = f"{self._course_popdown()}.f.l"
            size = int(self.tk.call(listbox, "size"))
            if size <= 0:
                return
            selected = self.tk.call(listbox, "curselection")
            if isinstance(selected, (tuple, list)):
                selected = selected[0] if selected else ""
            text = str(selected).strip().split()
            if text:
                index = max(0, min(size - 1, int(text[0]) + step))
            else:
                index = 0 if step > 0 else size - 1
            self.tk.call(listbox, "selection", "clear", 0, "end")
            self.tk.call(listbox, "activate", index)
            self.tk.call(listbox, "selection", "set", index)
            self.tk.call(listbox, "see", index)
        except (tk.TclError, ValueError):  # pragma: no cover - Tk build detail
            pass

    def _on_course_return(self, event: object | None = None) -> str:
        """Pick the highlighted course when the list is open, else add."""
        if self._course_popdown_visible():
            try:
                listbox = f"{self._course_popdown()}.f.l"
                size = int(self.tk.call(listbox, "size"))
                if size > 0:
                    self.tk.call("ttk::combobox::LBSelected", listbox)
                    self._course_live_filter = False
                    self._focus_active_input()
                    return "break"
            except tk.TclError:  # pragma: no cover - Tk build detail
                pass
        return self._add_course(event)

    def _on_course_escape(self, _event: object | None = None) -> str | None:
        """Close the open course list without cancelling an edit."""
        if self._course_popdown_visible():
            self._course_live_filter = False
            self._unpost_course_dropdown()
            return "break"
        return None

    def _on_course_focus_out(self, _event: object | None = None) -> None:
        """Check shortly after focus leaves whether the course list should close.

        Tk briefly moves focus to the popdown list while mapping it (we hand it
        straight back to the entry), so checking immediately would close the
        list the moment it opens. Waiting for idle lets that settle first.
        """
        if self._course_focus_job is not None:
            try:
                self.after_cancel(self._course_focus_job)
            except tk.TclError:
                pass
            self._course_focus_job = None
        try:
            self._course_focus_job = self.after_idle(self._check_course_focus)
        except tk.TclError:  # pragma: no cover - depends on the Tk build
            self._course_focus_job = None

    def _check_course_focus(self) -> None:
        """Close live filtering once focus has really moved elsewhere."""
        self._course_focus_job = None
        try:
            focus = str(self.tk.call("focus"))
            popdown = self._course_popdown()
        except tk.TclError:
            return
        if focus == str(self.course_combo):
            return
        if focus and (focus == popdown or focus.startswith(popdown + ".")):
            # Focus wandered onto the list window (mouse wheel/scrollbar):
            # keep the list open and put the cursor back in the entry.
            try:
                self.tk.call("focus", "-force", self.course_combo)
            except tk.TclError:
                pass
            return
        self._course_live_filter = False
        self._unpost_course_dropdown()

    def _on_course_chosen(self, _event: object | None = None) -> None:
        """Fill in the name and ECTS of the course picked from the list."""
        course = find_catalog_course(self.course_catalog, self.name_var.get())
        if course is None:
            return
        self._apply_catalog_course(course)
        self._update_assistant("catalog_pick")
        self._focus_active_input()

    def _apply_catalog_course(self, course: CatalogCourse) -> None:
        """Put a catalog course's subject name and ECTS into the form."""
        self._course_typing = False
        self._course_live_filter = False
        self._unpost_course_dropdown()
        self.name_var.set(course.subject)
        self.credits_var.set(format_number(course.ects, 10))
        self._update_preview()

    # -- input modes and preview -------------------------------------------

    def _sync_mode_widgets(self) -> None:
        """Show the grade dropdown or the score box for the active mode."""
        mode = self.mode_var.get()
        if mode == MODE_GRADE:
            self.score_entry.grid_remove()
            self.grade_combo.grid()
            self.input_label.configure(text="Predicted grade")
        else:
            self.grade_combo.grid_remove()
            self.score_entry.grid()
            self.input_label.configure(text="Predicted score (0\u2013100)")
        self._shown_mode = mode

    def _focus_active_input(self) -> None:
        if self.mode_var.get() == MODE_GRADE:
            self.grade_combo.focus_set()
        else:
            self.score_entry.focus_set()

    def _on_mode_changed(self) -> None:
        if self.mode_var.get() == self._shown_mode:
            # Clicking the already-active mode should not wipe the input.
            self._focus_active_input()
            return
        self._sync_mode_widgets()
        # Start the newly selected mode with an empty field so a value left
        # over from the other mode can never be added by mistake.
        self.grade_var.set("")
        self.score_var.set("")
        self._update_preview()
        self._update_assistant(
            "grade_mode" if self.mode_var.get() == MODE_GRADE else "score_mode"
        )
        self._focus_active_input()

    # -- feedback and preview ----------------------------------------------

    def _set_feedback(
        self, text: str, kind: str = "hint", *, error: bool = False
    ) -> None:
        self._feedback_kind = "error" if error else kind
        self._feedback_is_error = self._feedback_kind == "error"
        self.feedback_label.configure(text=text, fg=self._feedback_color())

    def _on_other_field_changed(self, *_args: object) -> None:
        # Any edit clears a stale validation error and refreshes the live
        # preview (credits change the quality points and projected GPA).
        self._update_preview()

    def _autocorrect_typed_grade(self) -> str:
        """Make typed grade letters uppercase (``aa`` -> ``AA``).

        Unknown text is left as typed so the preview and Add subject reject
        it instead of guessing at a grade.
        """
        raw = self.grade_var.get()
        code = raw.strip().upper()
        if code in GRADE_BY_CODE and raw != code:
            self._correcting_grade = True
            try:
                self.grade_var.set(code)
            finally:
                self._correcting_grade = False
            return code
        return raw

    def _update_preview(self, *_args: object) -> None:
        if self.mode_var.get() == MODE_GRADE:
            if self._correcting_grade:
                return
            raw = self._autocorrect_typed_grade().strip()
            if not raw:
                self._set_feedback(PREVIEW_HINT_GRADE)
                self._highlight_band(None)
                return
            try:
                band = parse_grade(raw)
            except InputError:
                self._set_feedback(GRADE_HELP)
                self._highlight_band(None)
                return
            if band is NA_GRADE_BAND:
                detail = "Counts like FF"
            else:
                detail = f"Score: {band.score_label}"
            text = (
                f"Predicted grade: {band.grade} ({band.coefficient:.1f})  "
                f"\u2022  ECTS: {band.ects_grade}  "
                f"\u2022  {detail}"
            )
            self._set_feedback(self._with_credit_preview(text, band), "accent")
            self._highlight_band(band.grade)
            return

        raw = self.score_var.get().strip()
        if not raw:
            self._set_feedback(PREVIEW_HINT_SCORE)
            self._highlight_band(None)
            return
        try:
            score = parse_score(raw)
        except InputError:
            self._set_feedback(INVALID_PREVIEW_HINT)
            self._highlight_band(None)
            return

        band = grade_for_score(score)
        text = (
            f"Predicted grade: {band.grade} ({band.coefficient:.1f})  "
            f"\u2022  ECTS: {band.ects_grade}"
        )
        self._set_feedback(self._with_credit_preview(text, band), "accent")
        self._highlight_band(band.grade)

    def _with_credit_preview(self, text: str, band: GradeBand) -> str:
        """Extend the grade preview with quality points and the new GPA."""
        raw = self.credits_var.get().strip()
        if not raw:
            return text
        try:
            credits = parse_credits(raw)
        except InputError:
            return text  # don't turn a half-typed credit value into an error

        if credits == 0:
            # A 0-credit subject never changes quality points or the GPA.
            return text + "  \u2022  0 ECTS \u2192 no GPA change"

        points = band.coefficient * credits
        suffix = (
            f"  \u2022  {format_number(credits)} ECTS \u2192 "
            f"{points:.2f} quality pts"
        )

        projected = Course("Projected", band.grade, credits)
        candidates = list(self.courses)
        editing = (
            self._editing_index is not None
            and 0 <= self._editing_index < len(candidates)
        )
        if editing:
            candidates[self._editing_index] = projected  # type: ignore[index]
        else:
            candidates.append(projected)
        try:
            result = calculate_gpa(candidates)
        except ValueError:
            return text + suffix
        label = "Updated GPA" if editing else "Projected GPA"
        return text + suffix + f"  \u2022  {label}: {result.gpa:.2f}"

    def _highlight_band(self, grade: str | None) -> None:
        for band in GRADE_OPTIONS:
            self.scale_tree.item(
                band.grade, tags=("highlight",) if band.grade == grade else ()
            )

    # -- actions ------------------------------------------------------------

    def _add_course(self, _event: object | None = None) -> str:
        # A bare course code (or a label pasted back from the list) chooses
        # that course, exactly like picking it from the dropdown. A name that
        # already is the catalog label keeps any ECTS the user edited by hand.
        chosen = find_catalog_course(self.course_catalog, self.name_var.get())
        filled_from_code = (
            chosen is not None and self.name_var.get().strip() != chosen.subject
        )
        if chosen is not None and filled_from_code:
            self._apply_catalog_course(chosen)
        editing = (
            self._editing_index is not None
            and 0 <= self._editing_index < len(self.courses)
        )
        if editing:
            # Keep the original name when the edit leaves the name blank.
            fallback_name = self.courses[self._editing_index].name  # type: ignore[index]
        else:
            fallback_name = next_default_subject_name(
                course.name for course in self.courses
            )
        try:
            if self.mode_var.get() == MODE_GRADE:
                course = create_course_from_grade(
                    self.name_var.get(),
                    self.grade_var.get(),
                    self.credits_var.get(),
                    fallback_name,
                )
            else:
                course = create_course(
                    self.name_var.get(),
                    self.score_var.get(),
                    self.credits_var.get(),
                    fallback_name,
                )
        except InputError as exc:
            self._set_feedback(str(exc), error=True)
            widget = {
                "name": self.name_entry,
                "grade": self.grade_combo,
                "score": self.score_entry,
                "credits": self.credits_entry,
            }.get(exc.field)
            if widget is not None:
                widget.focus_set()
                if widget is not self.grade_combo:
                    widget.selection_range(0, "end")
            if exc.field == "credits" and self.credits_var.get().strip():
                self._update_assistant("ects_error")
            else:
                self._update_assistant("add_error")
            return "break"

        previous_credits: float | None = None
        if editing:
            index = self._editing_index
            assert index is not None
            old_course = self.courses[index]
            previous_credits = old_course.credits
            self._push_undo(
                [(index, old_course)],
                f"editing {old_course.name}",
            )
            self.courses[index] = course
        else:
            self.courses.append(course)
            # Adding a subject means the user is past the welcome screen even
            # if they never pressed its Start button.
            self._onboarded = True
            self._hide_welcome()
        band = course.band
        if editing:
            if course.credits != previous_credits:
                if course.credits == 0:
                    assistant_tip = "zero_ects"
                elif previous_credits == 0:
                    assistant_tip = "ects_fixed"
                else:
                    assistant_tip = "ects_edited"
            else:
                assistant_tip = "updated"
        elif course.credits == 0:
            assistant_tip = "zero_ects"
        elif len(self.courses) == 1:
            assistant_tip = "first_subject"
        elif filled_from_code:
            assistant_tip = "code_added"
        elif chosen is not None:
            assistant_tip = "added_from_list"
        else:
            assistant_tip = "added"
        self._finish_editing()

        self._refresh(assistant_tip)

        # Clearing the active input also resets the preview/highlight. Close
        # any open course list and stop live filtering until reopened.
        self._course_typing = False
        self._course_live_filter = False
        self._unpost_course_dropdown()
        self.name_var.set("")
        self.grade_var.set("")
        self.score_var.set("")
        self.credits_var.set("")

        if editing:
            if course.credits == 0:
                self._set_feedback(
                    f"Updated {course.name}! 0 ECTS \u2014 this subject "
                    "does not affect your GPA.",
                    "accent",
                )
            else:
                self._set_feedback(
                    f"Updated {course.name}!  Grade {band.grade} "
                    f"({band.coefficient:.1f})  \u2022  ECTS {band.ects_grade}",
                    "accent",
                )
        elif course.credits == 0:
            self._set_feedback(
                "Added! 0 ECTS \u2014 this subject does not affect your GPA.",
                "accent",
            )
        else:
            self._set_feedback(
                f"Added!  Grade {band.grade} ({band.coefficient:.1f})  "
                f"\u2022  ECTS {band.ects_grade}",
                "accent",
            )
        self.name_entry.focus_set()
        return "break"

    # -- editing and undo ---------------------------------------------------

    def _finish_editing(self) -> None:
        """Leave edit mode (used after saving or cancelling an edit)."""
        self._editing_index = None
        self.add_button.configure(text="Add subject")
        self.cancel_edit_button.pack_forget()
        self.add_title_label.configure(text="Add a subject")

    def _start_edit(self, _event: object | None = None) -> str:
        selection = self.course_tree.selection()
        if not selection:
            return "break"
        try:
            index = int(selection[0])
        except ValueError:
            return "break"
        if not (0 <= index < len(self.courses)):
            return "break"

        course = self.courses[index]
        self._editing_index = index
        self.add_button.configure(text="Save changes")
        self.add_title_label.configure(text="Edit subject")
        if not self.cancel_edit_button.winfo_manager():
            self.cancel_edit_button.pack(side="right", padx=(0, self.px(8)))

        # The name/credits traces refresh the preview; set the mode first so
        # the grade or score field is visible before its value is restored.
        self._course_typing = False
        self._course_live_filter = False
        self.name_var.set(course.name)
        self.credits_var.set(format_number(course.credits, 10))
        if course.score is not None:
            self.mode_var.set(MODE_SCORE)
            self._sync_mode_widgets()
            self.grade_var.set("")
            self.score_var.set(format_number(course.score, 10))
        else:
            self.mode_var.set(MODE_GRADE)
            self._sync_mode_widgets()
            self.score_var.set("")
            self.grade_var.set(course.grade)

        self._update_action_buttons()
        self._set_feedback(
            f"Editing \u201c{course.name}\u201d. Press Esc to cancel.",
            "accent",
        )
        self._update_assistant("editing")
        self.name_entry.focus_set()
        self.name_entry.selection_range(0, "end")
        return "break"

    def _cancel_edit(self) -> str:
        if self._editing_index is None:
            return "break"
        self._finish_editing()
        self.name_var.set("")
        self.grade_var.set("")
        self.score_var.set("")
        self.credits_var.set("")
        self._update_preview()
        self._update_action_buttons()
        self._update_assistant("edit_cancelled")
        self.name_entry.focus_set()
        return "break"

    def _on_course_double_click(self, event: tk.Event) -> str | None:
        item = self.course_tree.identify_row(event.y)
        if not item:
            return None
        self.course_tree.selection_set(item)
        self.course_tree.focus(item)
        return self._start_edit()

    def _on_escape_key(self, _event: object | None = None) -> str:
        if self._editing_index is not None:
            return self._cancel_edit()
        return "break"

    def _record_undo(
        self,
        description: str,
        items: list[tuple[int, Course]],
        snapshot: list[Course] | None = None,
        semesters_snapshot: list[Semester] | None = None,
    ) -> None:
        copied_semesters: list[Semester] | None = None
        if semesters_snapshot is not None:
            copied_semesters = [
                Semester(semester.name, list(semester.courses))
                for semester in semesters_snapshot
            ]
        self._undo_stack.append(
            (
                description,
                list(items),
                snapshot,
                copied_semesters,
                self.active_semester_index,
            )
        )
        if len(self._undo_stack) > MAX_UNDO_STEPS:
            del self._undo_stack[0]

    def _push_undo(
        self, items: list[tuple[int, Course]], description: str
    ) -> None:
        if not items:
            return
        self._record_undo(description, items)

    def _undo(self) -> str:
        if self._editing_index is not None:
            return "break"
        if not self._undo_stack:
            if self.courses:
                self._update_assistant("undo_empty")
            return "break"
        (
            description,
            items,
            snapshot,
            semesters_snapshot,
            active_index,
        ) = self._undo_stack.pop()
        if semesters_snapshot is not None:
            self.semesters = [
                Semester(semester.name, list(semester.courses))
                for semester in semesters_snapshot
            ]
            self.active_semester_index = max(
                0, min(active_index, len(self.semesters) - 1)
            )
            self.courses = self.semesters[self.active_semester_index].courses
            self._sync_semester_controls()
        elif snapshot is not None:
            self.courses[:] = list(snapshot)
        else:
            for index, course in sorted(items, key=lambda pair: pair[0]):
                position = max(0, min(index, len(self.courses)))
                self.courses.insert(position, course)
        self._refresh("undo")
        self._update_preview()
        self._set_feedback(f"Undid {description}.", "accent")
        self._update_action_buttons()
        return "break"

    def _on_undo_key(self, _event: object | None = None) -> str:
        return self._undo()

    def _remove_selected(self) -> None:
        selection = self.course_tree.selection()
        if not selection:
            return
        removed: list[tuple[int, Course]] = []
        for item in sorted(selection, key=lambda value: int(value), reverse=True):
            index = int(item)
            if 0 <= index < len(self.courses):
                removed.append((index, self.courses[index]))
                del self.courses[index]
        if not removed:
            return
        removed.sort(key=lambda pair: pair[0])
        if len(removed) == 1:
            description = f"removing {removed[0][1].name}"
        else:
            description = f"removing {len(removed)} subjects"
        self._push_undo(removed, description)
        if not self.courses:
            assistant_tip = "removed_last"
        elif len(removed) > 1:
            assistant_tip = "removed_multiple"
        else:
            assistant_tip = "removed"
        self._refresh(assistant_tip)
        self._update_preview()
        self._set_feedback(f"Removed {description}. Press Undo to restore.", "accent")

    def _clear_all(self) -> None:
        if not self.courses:
            return
        count = len(self.courses)
        subject_word = "subject" if count == 1 else "subjects"
        if not messagebox.askyesno(
            "Clear all subjects",
            f"Remove all {count} {subject_word} from this semester?",
            parent=self,
        ):
            self._update_assistant("clear_cancelled")
            return
        items = list(enumerate(self.courses))
        if self._editing_index is not None:
            self._cancel_edit()
        self._push_undo(items, f"clearing {count} {subject_word}")
        self.courses.clear()
        self._refresh("cleared")
        self._update_preview()
        self._set_feedback(
            f"Cleared {count} {subject_word}. Press Undo to restore.", "accent"
        )
        if self._editing_index is None:
            self.name_entry.focus_set()

    def _on_course_selected(self, _event: object | None = None) -> None:
        self._highlight_selected_course()
        self._update_action_buttons()

    def _highlight_selected_course(self) -> None:
        selected = set(self.course_tree.selection())
        for item in self.course_tree.get_children():
            self.course_tree.item(
                item, tags=("selected",) if item in selected else ()
            )

    def _on_delete_key(self, _event: object | None = None) -> str:
        self._remove_selected()
        return "break"

    # -- assistant ----------------------------------------------------------

    def _toggle_assistant(self) -> str:
        """Show or hide Mr. Papers; the choice is remembered in the session."""
        self.set_assistant_enabled(not self._assistant_enabled)
        return "break"

    def set_assistant_enabled(self, enabled: bool, *, save: bool = True) -> None:
        """Turn Mr. Papers on or off, updating the layout and saved session."""
        was_enabled = self._assistant_enabled
        self._assistant_enabled = bool(enabled)
        self._apply_assistant_visibility()
        if self._assistant_enabled and not was_enabled:
            self._update_assistant()
        if save:
            self._save_session()

    def _apply_assistant_visibility(self) -> None:
        """Pack or hide the assistant strip and keep the toggle in sync."""
        if not hasattr(self, "assistant_frame"):
            return
        enabled = self._assistant_enabled
        if hasattr(self, "assistant_toggle_button"):
            self.assistant_toggle_button.configure(
                text="Hide Mr. Papers" if enabled else "Show Mr. Papers"
            )
        if hasattr(self, "_assistant_toggle_tooltip"):
            self._assistant_toggle_tooltip.text = (
                "Hide Mr. Papers for a calmer calculator"
                if enabled
                else "Bring Mr. Papers back for tips and roasts"
            )
        if enabled:
            if not self.assistant_frame.winfo_manager():
                table = getattr(self, "course_table_frame", None)
                options: dict[str, object] = {
                    "side": "bottom",
                    "fill": "x",
                    "pady": (0, self.px(8)),
                }
                if table is not None:
                    options["before"] = table
                self.assistant_frame.pack(**options)
            self._draw_assistant()
        else:
            self._assistant_voice_pending = None
            self._stop_assistant_voice()
            if self.assistant_frame.winfo_manager():
                self.assistant_frame.pack_forget()

    def _on_assistant_configure(self, _event: object | None = None) -> None:
        self._draw_assistant()

    def _on_assistant_clicked(self, event: object | None = None) -> str:
        """Clicking the mascot or bubble shows the next general tip.

        One small hidden spot on the mascot is different: poking him there
        starts the stop / warnings sequence. ``event`` may be None (or carry
        no coordinates), in which case the click counts as a normal one.
        """
        if not self._assistant_enabled:
            return "break"
        x = getattr(event, "x", None)
        y = getattr(event, "y", None)
        if (
            x is not None
            and y is not None
            and self._in_assistant_private_spot(float(x), float(y))
        ):
            return self._on_assistant_private_click()
        keys = ASSISTANT_TOUR
        current = self._assistant_tip.key
        if current in keys:
            key = keys[(keys.index(current) + 1) % len(keys)]
        elif current.startswith("verdict_"):
            # A live verdict is the last stop on the tour, so wrap around.
            key = keys[0]
        else:
            key = keys[0]
        if key == "verdict":
            tip = self._assistant_verdict_tip()
            if tip is None:
                tip = ASSISTANT_TIPS["verdict_empty"]
            self._assistant_override = tip.key
            self._set_assistant_tip(tip)
        else:
            self._assistant_override = key
            self._set_assistant_tip(ASSISTANT_TIPS[key])
        return "break"

    def _in_assistant_private_spot(self, x: float, y: float) -> bool:
        """True when a canvas click at (x, y) lands on the mascot's hidden spot."""
        geometry = self._assistant_geometry
        if geometry is None:
            return False
        ox, oy, k = geometry
        x0, y0, x1, y1 = ASSISTANT_PRIVATE_SPOT
        return ox + x0 * k <= x <= ox + x1 * k and oy + y0 * k <= y <= oy + y1 * k

    def _on_assistant_private_click(self) -> str:
        """One poke on the hidden spot: stop, three warnings, then goodbye."""
        if self._assistant_close_job is not None:
            # He is already saying goodbye; one more poke sends you off now.
            self._on_close()
            return "break"
        step = min(self._assistant_private_step, len(ASSISTANT_PRIVATE_KEYS) - 1)
        key = ASSISTANT_PRIVATE_KEYS[step]
        self._assistant_private_step += 1
        self._assistant_override = key
        self._set_assistant_tip(ASSISTANT_TIPS[key])
        if step == len(ASSISTANT_PRIVATE_KEYS) - 1:
            self._schedule_close_after_goodbye()
        return "break"

    def _assistant_voice_duration_ms(self, key: str) -> int | None:
        """Length in milliseconds of the recorded clip for ``key``, if present."""
        path = assistant_voice_path(key)
        if not os.path.exists(path):
            return None
        try:
            import wave
        except ImportError:  # pragma: no cover - wave ships with CPython
            return None
        try:
            with wave.open(path, "rb") as clip:
                frames = clip.getnframes()
                rate = clip.getframerate()
        except (OSError, EOFError, wave.Error):
            return None
        if rate <= 0 or frames <= 0:
            return None
        return int(round(frames * 1000.0 / rate))

    def _goodbye_delay_ms(self) -> int:
        """How long to wait before closing, so warning three can be heard."""
        clip_ms = self._assistant_voice_duration_ms(ASSISTANT_PRIVATE_KEYS[-1])
        if clip_ms is None:
            return ASSISTANT_GOODBYE_DELAY_MS
        return min(
            ASSISTANT_GOODBYE_MAX_MS,
            max(ASSISTANT_GOODBYE_MIN_MS, clip_ms + ASSISTANT_GOODBYE_GRACE_MS),
        )

    def _schedule_close_after_goodbye(self) -> None:
        """Close the app by itself once the final warning has had its say."""
        delay = self._goodbye_delay_ms()
        self._assistant_close_job = self.after(delay, self._close_after_goodbye)

    def _close_after_goodbye(self) -> None:
        self._assistant_close_job = None
        self._on_close()

    def _contextual_assistant_tip(self) -> AssistantTip:
        """Pick the tip that fits what is on screen right now."""
        on_target_tab = self.planner_tab_var.get() == PLANNER_TARGET
        if on_target_tab and self._assistant_plan is not None:
            status_keys = {
                TARGET_IMPOSSIBLE: "target_impossible",
                TARGET_ACHIEVED: "target_achieved",
                TARGET_SECURED: "target_secured",
                TARGET_REACHABLE: "target_reachable",
                TARGET_NOT_ENOUGH: "target_not_enough",
                TARGET_EMPTY: "target_empty",
            }
            key = status_keys.get(self._assistant_plan.status)
            if key is not None:
                return ASSISTANT_TIPS[key]
        if any(course.credits == 0 for course in self.courses):
            return ASSISTANT_TIPS["zero_ects"]
        if not self.courses:
            return ASSISTANT_TIPS["greeting"]
        if on_target_tab:
            return ASSISTANT_TIPS["target_tab"]
        verdict = self._assistant_verdict_tip()
        if verdict is not None:
            return verdict
        return ASSISTANT_TIPS["ects"]

    def _assistant_verdict_tip(self) -> AssistantTip | None:
        """Roast or compliment the live CGPA (or GPA) for the current state."""
        metric = "GPA"
        value: float | None = None
        if len(self.semesters) > 1 and self._cumulative_value is not None:
            metric = "CGPA"
            value = self._cumulative_value
        elif self.courses and sum(course.credits for course in self.courses) > 0:
            try:
                value = calculate_gpa(self.courses).gpa
            except ValueError:
                value = None
        if value is None:
            return None
        key, pose, text = assistant_verdict(
            value, metric, self._assistant_verdict_step
        )
        self._assistant_verdict_step += 1
        return AssistantTip(key, pose, text)

    def _update_assistant(self, event_key: str | None = None) -> None:
        """Show the reaction tip ``event_key``, or the contextual tip."""
        if not hasattr(self, "assistant_canvas"):
            return
        if event_key is None:
            self._assistant_override = None
            tip = self._contextual_assistant_tip()
        elif event_key == "verdict":
            self._assistant_override = "verdict"
            verdict = self._assistant_verdict_tip()
            tip = verdict if verdict is not None else ASSISTANT_TIPS["verdict_empty"]
        else:
            self._assistant_override = event_key
            tip = ASSISTANT_TIPS[event_key]
            if event_key in ASSISTANT_VERDICT_EVENTS:
                # A first import into an empty semester keeps its CSV tip;
                # the next change starts the roast/compliment reactions.
                empty_import = (
                    event_key == "imported"
                    and self._assistant_import_from_empty
                )
                if event_key == "imported":
                    self._assistant_import_from_empty = False
                if not empty_import:
                    verdict = self._assistant_verdict_tip()
                    if verdict is not None:
                        tip = verdict
        self._set_assistant_tip(tip)

    def _set_assistant_tip(self, tip: AssistantTip) -> None:
        # Compare with the last tip the assistant spoke, not just the one on
        # screen, so the very first greeting gets its clip too while a
        # repaint or a repeat of the same tip stays silent.
        changed = tip.key != self._assistant_spoken_key
        self._assistant_tip = tip
        if not self._assistant_enabled:
            return
        self._draw_assistant()
        if not changed:
            return
        self._assistant_spoken_key = tip.key
        self._assistant_voice_pending = None
        self._play_assistant_voice(tip.key)

    def _play_assistant_voice(self, key: str) -> None:
        """Play the optional recorded clip for ``key`` (Windows, WAV only).

        No clips ship with the app yet: drop a WAV named after the tip key
        into ``assets/voice/`` and it is played whenever that tip appears.
        Sessions without a session path (tests and scripts) stay silent, and
        other platforms simply skip playback.
        """
        if sys.platform != "win32" or not self._session_path:
            return
        path = assistant_voice_path(key)
        if not os.path.exists(path):
            return
        if not self._animations_enabled():
            # The window may not be mapped yet (first launch): remember the
            # clip and play it from _on_window_mapped once it is visible.
            self._assistant_voice_pending = key
            return
        self._assistant_voice_pending = None
        self._stop_assistant_voice()
        try:
            import winsound

            winsound.PlaySound(
                path,
                winsound.SND_FILENAME
                | winsound.SND_ASYNC
                | winsound.SND_NODEFAULT,
            )
        except (ImportError, RuntimeError):
            pass

    def _stop_assistant_voice(self) -> None:
        if sys.platform != "win32":
            return
        try:
            import winsound

            winsound.PlaySound(None, winsound.SND_PURGE)
        except (ImportError, RuntimeError):
            pass

    def _on_window_mapped(self, event: object | None = None) -> None:
        """Play a clip that was requested before the window was visible."""
        widget = getattr(event, "widget", None)
        if widget is not None and widget is not self:
            return
        if self._assistant_voice_pending:
            key = self._assistant_voice_pending
            self._assistant_voice_pending = None
            self._play_assistant_voice(key)

    def _wrap_assistant_text(
        self, text: str, max_width: int
    ) -> list[list[tuple[str, bool]]]:
        """Split ``text`` into lines of (word, is_bold) that fit ``max_width``."""
        words = text.split()
        if not words:
            return [[("", False)]]
        bold = self._assistant_bold_font
        regular = self._assistant_regular_font
        space = regular.measure(" ")
        lines: list[list[tuple[str, bool]]] = []
        current: list[tuple[str, bool]] = []
        width = 0
        for index, word in enumerate(words):
            is_bold = index == 0 and word == ASSISTANT_TIP_PREFIX
            font = bold if is_bold else regular
            extra = font.measure(word) + (space if current else 0)
            if current and width + extra > max_width:
                lines.append(current)
                current = []
                width = 0
                extra = font.measure(word)
            current.append((word, is_bold))
            width += extra
        if current:
            lines.append(current)
        return lines

    def _draw_assistant(self) -> None:
        """Repaint the stick-man mascot and his speech bubble."""
        if not hasattr(self, "assistant_canvas"):
            return
        canvas = self.assistant_canvas
        try:
            canvas.delete("all")
        except tk.TclError:
            return
        theme = self.theme
        px = self.px
        tip = self._assistant_tip
        dark = self.theme_name == THEME_DARK
        # Light: burgundy mascot, white bubble with a burgundy outline (the
        # approved design). Dark: lifted rose mascot, wine-tinted bubble.
        line = theme.accent_text if dark else theme.accent
        bubble_fill = theme.accent_soft if dark else theme.card
        gold = theme.result_bar
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 1:
            width = px(500)
        if height <= 1:
            height = px(ASSISTANT_CANVAS_HEIGHT)

        # Stick man in the lower-left corner, in the approved 210 x 240 cell.
        mascot_h = min(float(height), float(px(ASSISTANT_MASCOT_HEIGHT)))
        k = mascot_h / 240.0
        cell_w = 210.0 * k
        ox = 0.0
        oy = (height - mascot_h) / 2.0
        # Remembered so a click can be mapped back into the mascot's units.
        self._assistant_geometry = (ox, oy, k)
        self._draw_stickman(canvas, ox, oy, k, tip.pose, line, gold, theme.card)

        # Speech bubble to the right, wrapping the tip text inside it.
        pad_x = float(px(14))
        pad_y = float(px(9))
        tail = float(px(11))
        x1 = cell_w + tail + float(px(4))
        x2 = max(x1 + float(px(160)), float(width) - float(px(2)))
        lines = self._wrap_assistant_text(tip.text, int(x2 - x1 - 2 * pad_x))
        bold_font = self._assistant_bold_font
        regular_font = self._assistant_regular_font
        line_h = regular_font.metrics("linespace") + px(1)
        bubble_h = 2 * pad_y + len(lines) * line_h
        mid_y = height / 2.0
        y1 = round(mid_y - bubble_h / 2.0)
        y2 = y1 + bubble_h
        tail_half = float(px(6))
        outline = float(max(2, px(2)))

        canvas.create_polygon(
            *rounded_rect_points(x1, y1, x2, y2, float(px(14))),
            smooth=True,
            splinesteps=12,
            fill=bubble_fill,
            outline=line,
            width=outline,
            tags=("assistant-bubble",),
        )
        # Tail: a filled triangle pointing at the mascot, then a small patch
        # that hides its base line so the bubble opens into the tail.
        canvas.create_polygon(
            x1 - tail,
            mid_y,
            x1 + tail_half,
            mid_y - tail_half,
            x1 + tail_half,
            mid_y + tail_half,
            fill=bubble_fill,
            outline=line,
            width=outline,
            joinstyle=tk.ROUND,
            tags=("assistant-tail",),
        )
        canvas.create_rectangle(
            x1 + 1,
            mid_y - tail_half + 2,
            x1 + tail_half + 1,
            mid_y + tail_half - 2,
            fill=bubble_fill,
            outline=bubble_fill,
            tags=("assistant-tail",),
        )

        # Words are drawn one by one so "Tip:" can be bold in the accent
        # colour while the rest of the sentence uses the body ink colour.
        space = regular_font.measure(" ")
        text_x = x1 + pad_x
        text_y = y1 + pad_y
        for row, words in enumerate(lines):
            x = text_x
            y = text_y + row * line_h
            for word, is_bold in words:
                font = bold_font if is_bold else regular_font
                canvas.create_text(
                    x,
                    y,
                    text=word,
                    anchor="nw",
                    font=font,
                    fill=theme.accent_text if is_bold else theme.ink,
                    tags=("assistant-text",),
                )
                x += font.measure(word) + space

    def _draw_stickman(
        self,
        canvas: tk.Canvas,
        ox: float,
        oy: float,
        k: float,
        pose: str,
        line: str,
        gold: str,
        head_fill: str,
    ) -> None:
        """Draw the approved stick-man mascot in local 210 x 240 units.

        ``k`` is pixels per local unit. The arms, legs, mortarboard and props
        follow ``design/stickman_concept.png`` (wave, tip, thumbs, think); the
        extra ``cross`` pose (arms folded, frowning) is only used for the
        stop / warning reactions on his hidden spot.
        """
        if pose not in (
            ASSISTANT_POSE_WAVE,
            ASSISTANT_POSE_TIP,
            ASSISTANT_POSE_THUMBS,
            ASSISTANT_POSE_THINK,
            ASSISTANT_POSE_CROSS,
        ):
            pose = ASSISTANT_POSE_WAVE
        tags = ("assistant-mascot",)

        def p(x: float, y: float) -> tuple[float, float]:
            return (ox + x * k, oy + y * k)

        def stroke(units: float) -> int:
            return max(2, int(round(units * k)))

        def path(
            points: Iterable[tuple[float, float]],
            units: float,
            color: str | None = None,
        ) -> None:
            coords: list[float] = []
            for x, y in points:
                px_x, px_y = p(x, y)
                coords.extend((px_x, px_y))
            canvas.create_line(
                *coords,
                fill=color or line,
                width=stroke(units),
                capstyle=tk.ROUND,
                joinstyle=tk.ROUND,
                tags=tags,
            )

        def circle(
            x: float,
            y: float,
            r: float,
            *,
            fill: str,
            outline: str = "",
            units: float = 0.0,
        ) -> None:
            a = p(x - r, y - r)
            b = p(x + r, y + r)
            options: dict[str, object] = {
                "fill": fill,
                "outline": outline or fill,
                "tags": tags,
            }
            if outline:
                options["width"] = stroke(units)
            canvas.create_oval(a[0], a[1], b[0], b[1], **options)

        def arc(
            x0: float,
            y0: float,
            x1: float,
            y1: float,
            start: float,
            end: float,
            units: float,
        ) -> None:
            # The design sheet uses PIL angles (clockwise from 3 o'clock with
            # y pointing down); Tk measures anticlockwise from 3 o'clock.
            a = p(x0, y0)
            b = p(x1, y1)
            canvas.create_arc(
                a[0],
                a[1],
                b[0],
                b[1],
                start=-end,
                extent=end - start,
                style=tk.ARC,
                outline=line,
                width=stroke(units),
                tags=tags,
            )

        limb = 8.5

        # Arms first so the body and head cover the shoulder joins.
        if pose == ASSISTANT_POSE_WAVE:
            path([(95, 110), (74, 128), (69, 152)], limb)
            path([(105, 110), (134, 102), (146, 76)], limb)
            arc(146, 64, 165, 88, -42, 42, 3.6)
            arc(152, 55, 178, 97, -42, 42, 3.6)
        elif pose == ASSISTANT_POSE_TIP:
            path([(95, 110), (74, 128), (69, 152)], limb)
            path([(105, 110), (132, 122), (143, 98)], limb)
            path([(143, 98), (149, 84)], 6.2)
        elif pose == ASSISTANT_POSE_THUMBS:
            path([(95, 110), (74, 128), (69, 152)], limb)
            path([(105, 110), (134, 124), (141, 108)], limb)
        elif pose == ASSISTANT_POSE_CROSS:
            # Arms folded across the chest, elbows out.
            path([(95, 110), (78, 130), (117, 136)], limb)
            path([(105, 110), (122, 130), (83, 141)], limb)
        else:  # thinking
            path([(95, 110), (74, 128), (69, 152)], limb)
            path([(105, 110), (138, 138), (120, 96)], limb)

        # Body and legs.
        path([(100, 88), (100, 170)], limb)
        path([(100, 170), (81, 226)], limb)
        path([(100, 170), (120, 226)], limb)

        if pose == ASSISTANT_POSE_THUMBS:
            circle(141, 106, 9.5, fill=line)
            path([(143, 104), (148, 84)], 7.4)
        elif pose == ASSISTANT_POSE_THINK:
            circle(120, 94, 6.4, fill=line)

        # Head.
        circle(100, 60, 27, fill=head_fill, outline=line, units=limb)

        # Mortarboard cap with tassel (matches the app icon).
        board: list[float] = []
        for x, y in ((100, 12), (142, 30), (100, 48), (58, 30)):
            px_x, px_y = p(x, y)
            board.extend((px_x, px_y))
        canvas.create_polygon(
            *board,
            fill=line,
            outline=line,
            joinstyle=tk.ROUND,
            tags=tags,
        )
        path([(137, 32), (137, 52)], 4.4)
        circle(137, 55, 5.4, fill=line)

        # Face.
        eye_y = 60 if pose == ASSISTANT_POSE_THINK else 63
        circle(89, eye_y, 3.6, fill=line)
        circle(111, eye_y, 3.6, fill=line)
        if pose == ASSISTANT_POSE_CROSS:
            # Slanted brows and a frown to go with the folded arms.
            path([(84, 53), (95, 57)], 4.5)
            path([(116, 53), (105, 57)], 4.5)
            arc(88, 76, 112, 98, 205, 335, 5.5)
        elif pose == ASSISTANT_POSE_THUMBS:
            arc(81, 63, 119, 93, 15, 165, 6.0)
        elif pose == ASSISTANT_POSE_THINK:
            arc(92, 77, 108, 86, 30, 150, 5.0)
        else:
            arc(84, 64, 116, 88, 25, 155, 5.5)

        # Props.
        if pose == ASSISTANT_POSE_TIP:
            circle(172, 52, 15, fill=gold, outline=line, units=5)
            path([(165, 70), (179, 70)], 4.6)
            path([(168, 76), (176, 76)], 4.2)
            for x0, y0, x1, y1 in (
                (172, 33, 172, 26),
                (185, 40, 190, 35),
                (190, 52, 197, 52),
            ):
                path([(x0, y0), (x1, y1)], 4.0)
        elif pose == ASSISTANT_POSE_THINK:
            a = p(163, 35)
            canvas.create_text(
                a[0],
                a[1],
                text="?",
                font=(FONT, -max(10, int(round(64 * k))), "bold"),
                fill=line,
                anchor="center",
                tags=tags,
            )
        elif pose == ASSISTANT_POSE_THUMBS:
            for sx, sy in ((168, 70), (178, 92)):
                path([(sx - 5, sy), (sx + 5, sy)], 3.2, gold)
                path([(sx, sy - 5), (sx, sy + 5)], 3.2, gold)

    # -- rendering ----------------------------------------------------------

    def _on_course_yscroll(self, first: str, last: str) -> None:
        """Keep the scrollbar in sync and hide it when every row fits."""
        self.course_scrollbar.set(first, last)
        if float(first) <= 0.0 and float(last) >= 1.0:
            self.course_scrollbar.grid_remove()
        else:
            self.course_scrollbar.grid()

    def _refresh(self, assistant_tip: str | None = None) -> None:
        """Redraw the course table, summary and assistant from ``self.courses``."""
        self.course_tree.delete(*self.course_tree.get_children())

        for index, course in enumerate(self.courses):
            band = course.band
            self.course_tree.insert(
                "",
                "end",
                iid=str(index),  # row ids map straight back to self.courses
                values=(
                    course.name,
                    course.grade_label,
                    format_number(course.credits),
                    f"{band.coefficient:.1f}",
                    band.ects_grade,
                    f"{course.quality_points:.2f}",
                ),
            )

        count = len(self.courses)
        self.count_label.configure(
            text=f"{count} subject" if count == 1 else f"{count} subjects"
        )

        if self.courses:
            self.empty_label.place_forget()
        else:
            self.empty_label.place(relx=0.5, rely=0.58, anchor="center")

        self._update_result()
        self._update_action_buttons()
        self._update_assistant(assistant_tip)

    def _update_result(self) -> None:
        if not self.courses:
            self._animate_gpa(None)
            self.total_credits_label.configure(text="\u2014")
            self.total_points_label.configure(text="\u2014")
            self._update_cumulative()
            return

        if sum(course.credits for course in self.courses) <= 0:
            # Only 0-credit subjects so far: there is nothing to divide by.
            self._animate_gpa(None)
            self.total_credits_label.configure(text="0")
            self.total_points_label.configure(text="0.00")
            self._update_cumulative()
            return

        result = calculate_gpa(self.courses)
        self._animate_gpa(result.gpa)
        self.total_credits_label.configure(
            text=format_number(result.total_credits)
        )
        self.total_points_label.configure(
            text=f"{result.total_quality_points:.2f}"
        )
        self._update_cumulative()

    def _archived_results(self) -> list[GpaResult]:
        """Results of every other semester that has credit-bearing subjects."""
        results: list[GpaResult] = []
        for index, semester in enumerate(self.semesters):
            if index == self.active_semester_index or not semester.courses:
                continue
            try:
                results.append(calculate_gpa(semester.courses))
            except ValueError:
                continue
        return results

    def _set_cumulative(self, value: float | None, note: str) -> None:
        self._cumulative_value = value
        self._animate_metric("cgpa", self.cgpa_value_label, value)
        self.cgpa_note_label.configure(text=note)
        self._update_semester_summary()

    def _update_semester_summary(self) -> None:
        count = len(self.semesters)
        total = sum(
            course.credits
            for semester in self.semesters
            for course in semester.courses
        )
        word = "semester" if count == 1 else "semesters"
        text = f"{count} {word} \u00b7 {format_number(total)} ECTS"
        if self._cumulative_value is not None:
            text += f" \u00b7 CGPA {self._cumulative_value:.2f}"
        self.semester_summary_label.configure(text=text)

    def _update_cumulative(self, *_args: object) -> None:
        """Recompute the CGPA, then refresh the target-GPA planner."""
        self._recompute_cumulative()
        self._update_target_plan()

    def _recompute_cumulative(self) -> None:
        """Combine every saved semester (the CGPA is fully automatic)."""
        if len(self.semesters) <= 1:
            self._set_cumulative(None, CGPA_HINT_NO_SEMESTER)
            return
        current: GpaResult | None = None
        if self.courses and sum(course.credits for course in self.courses) > 0:
            current = calculate_gpa(self.courses)
        parts = self._archived_results()
        if current is not None:
            parts.append(current)
        combined = combine_semester_results(parts)
        if combined is None:
            self._set_cumulative(None, CGPA_HINT_NO_GRADES)
            return
        total_credits = sum(result.total_credits for result in parts)
        note = (
            f"All {len(self.semesters)} semesters \u00b7 "
            f"{format_number(total_credits)} ECTS"
        )
        self._set_cumulative(combined, note)

    # -- target GPA planner -------------------------------------------------

    def _on_target_field_changed(self, *_args: object) -> None:
        """Recalculate the target plan, then let the assistant react."""
        self._update_target_plan()
        if self.planner_tab_var.get() == PLANNER_TARGET:
            self._update_assistant()

    def _on_planner_tab_changed(self) -> None:
        """Flip the bottom-right card between the scale and the planner."""
        if self.planner_tab_var.get() == PLANNER_TARGET:
            self.scale_body.pack_forget()
            self.target_body.pack(fill="both", expand=True)
            self.planner_note_label.configure(text="Plan ahead")
            self.target_canvas.yview_moveto(0.0)
            self.after_idle(self._sync_target_scrollbar)
            if not (
                self.target_gpa_var.get().strip()
                or self.target_remaining_ects_var.get().strip()
            ):
                # A blank planner starts in the first box.
                self.target_gpa_entry.focus_set()
        else:
            self.target_body.pack_forget()
            self.scale_body.pack(fill="both", expand=True)
            self.planner_note_label.configure(text="4.00 = highest")
        self._update_assistant()

    def _plan_color(self, plan: TargetPlan) -> str:
        if plan.status in (TARGET_REACHABLE, TARGET_SECURED, TARGET_ACHIEVED):
            return self.theme.accent_text
        if plan.status == TARGET_IMPOSSIBLE:
            return self.theme.danger_text
        return self.theme.muted

    def _set_target_entry_styles(self, invalid: Iterable[str] = ()) -> None:
        """Outline the target boxes when one of them needs fixing."""
        invalid_fields = set(invalid)
        self.target_gpa_entry.configure(
            style="Invalid.TEntry" if "target" in invalid_fields else "TEntry"
        )
        self.target_remaining_ects_entry.configure(
            style="Invalid.TEntry" if "remaining" in invalid_fields else "TEntry"
        )

    def _set_target_cgpa_row_visible(self, visible: bool) -> None:
        if visible:
            self.target_cgpa_panel.pack(
                fill="x",
                pady=(self.px(7), 0),
                before=self.target_plan_hint_label,
            )
        else:
            self.target_cgpa_panel.pack_forget()

    def _clear_target_plan(self) -> None:
        """Empty both planner boxes and return to the friendly placeholder."""
        self.target_gpa_var.set("")
        self.target_remaining_ects_var.set("")
        self.target_gpa_entry.focus_set()

    def _reset_target_plan(
        self,
        hint: str,
        hint_color: str,
        invalid_fields: Iterable[str] = (),
        detail: str = TARGET_TILE_EMPTY,
    ) -> None:
        self._assistant_plan = None
        self._set_target_entry_styles(invalid_fields)
        self.target_semester_status_label.configure(text="", fg=self.theme.muted)
        self.target_semester_hero_label.configure(
            text="\u2014", fg=self.theme.muted
        )
        self.target_semester_hero_caption_label.configure(text="")
        self.target_semester_plan_label.configure(
            text=detail, fg=self.theme.muted
        )
        self.target_cgpa_status_label.configure(text="", fg=self.theme.muted)
        self.target_cgpa_plan_label.configure(text="\u2014", fg=self.theme.muted)
        self._set_target_cgpa_row_visible(False)
        self.target_plan_hint_label.configure(text=hint, fg=hint_color)

    def _update_target_plan(self, *_args: object) -> None:
        """Recalculate what average the remaining ECTS need for the target."""
        if not hasattr(self, "target_semester_plan_label"):
            return
        raw_target = self.target_gpa_var.get().strip()
        raw_remaining = self.target_remaining_ects_var.get().strip()
        has_input = bool(raw_target or raw_remaining)
        self.target_clear_button.state(
            ["!disabled"] if has_input else ["disabled"]
        )
        if not has_input:
            self._reset_target_plan(TARGET_HINT_DEFAULT, self.theme.muted)
            return
        if not raw_target:
            self._reset_target_plan(
                TARGET_HINT_MISSING_TARGET,
                self.theme.danger_text,
                ("target",),
                TARGET_TILE_FIX,
            )
            return
        # Check both boxes even if both are wrong, so each one that needs
        # fixing is outlined in red at the same time.
        invalid: list[str] = []
        error: str | None = None
        try:
            target = parse_target_gpa(raw_target)
        except InputError as exc:
            target = 0.0
            error = str(exc)
            invalid.append("target")
        try:
            remaining = (
                parse_remaining_ects(raw_remaining) if raw_remaining else 0.0
            )
        except InputError as exc:
            remaining = 0.0
            if error is None:
                error = str(exc)
            invalid.append("remaining")
        if error is not None:
            self._reset_target_plan(
                error, self.theme.danger_text, invalid, TARGET_TILE_FIX
            )
            return
        self._set_target_entry_styles(())

        archived = self._archived_results()
        current: GpaResult | None = None
        if self.courses and sum(course.credits for course in self.courses) > 0:
            current = calculate_gpa(self.courses)
        sem_credits = current.total_credits if current is not None else 0.0
        sem_points = (
            current.total_quality_points if current is not None else 0.0
        )
        cgpa_credits = sem_credits + sum(r.total_credits for r in archived)
        cgpa_points = sem_points + sum(
            r.total_quality_points for r in archived
        )

        semester_plan = plan_target_gpa(
            target, sem_credits, sem_points, remaining
        )
        cgpa_plan = plan_target_gpa(
            target, cgpa_credits, cgpa_points, remaining
        )
        # The assistant comments on the semester plan while the Target GPA
        # tab is open; it reads this cached value instead of recomputing.
        self._assistant_plan = semester_plan
        color = self._plan_color(semester_plan)
        hero, caption = target_plan_hero(semester_plan)
        self.target_semester_status_label.configure(
            text=target_plan_status_label(semester_plan), fg=color
        )
        self.target_semester_hero_label.configure(text=hero, fg=color)
        self.target_semester_hero_caption_label.configure(text=caption)
        self.target_semester_plan_label.configure(
            text=describe_target_plan_tile(semester_plan), fg=self.theme.ink
        )
        # The CGPA plan only adds information once another semester exists.
        if archived:
            self.target_cgpa_status_label.configure(
                text=target_plan_status_label(cgpa_plan),
                fg=self._plan_color(cgpa_plan),
            )
            self.target_cgpa_plan_label.configure(
                text=describe_target_plan(cgpa_plan), fg=self.theme.ink
            )
        else:
            self.target_cgpa_status_label.configure(
                text="", fg=self.theme.muted
            )
            self.target_cgpa_plan_label.configure(
                text="\u2014", fg=self.theme.muted
            )
        self._set_target_cgpa_row_visible(bool(archived))
        self.target_plan_hint_label.configure(
            text=TARGET_HINT_VALID, fg=self.theme.muted
        )

    def _copy_summary(self) -> None:
        if not self.courses:
            self._set_feedback(
                "Add at least one subject before copying a summary.", error=True
            )
            self._update_assistant("copy_empty")
            return
        summary = format_summary(self.courses)
        if self._cumulative_value is not None:
            summary += f"\n\nCumulative GPA: {self._cumulative_value:.2f} / 4.00"
        try:
            self.clipboard_clear()
            self.clipboard_append(summary)
            self.update_idletasks()
        except tk.TclError:
            self._set_feedback("Could not access the clipboard.", error=True)
            return
        self._set_feedback("Summary copied to the clipboard.", "accent")
        self._update_assistant("copied")

    def _export_csv(self) -> None:
        if not self.courses:
            self._set_feedback(
                "Add at least one subject before exporting.", error=True
            )
            self._update_assistant("export_empty")
            return
        semester = self._active_semester
        safe_name = (
            re.sub(r"[^A-Za-z0-9._-]+", "_", semester.name).strip("_") or "semester"
        )
        path = filedialog.asksaveasfilename(
            parent=self,
            title=f"Export {semester.name} as CSV",
            defaultextension=".csv",
            initialfile=f"{safe_name}_gpa.csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as handle:
                handle.write(courses_to_csv(self.courses))
        except OSError as exc:
            self._set_feedback(f"Could not export: {exc}", error=True)
            return
        count = len(self.courses)
        subject_word = "subject" if count == 1 else "subjects"
        self._set_feedback(
            f"Exported {count} {subject_word} to {os.path.basename(path)}.",
            "accent",
        )
        self._update_assistant("exported")

    def _export_all_csv(self) -> None:
        """Save every semester (with a Semester column) as one CSV file."""
        total_courses = sum(len(semester.courses) for semester in self.semesters)
        if total_courses == 0:
            self._set_feedback(
                "Add at least one subject before exporting.", error=True
            )
            self._update_assistant("export_empty")
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export all semesters as CSV",
            defaultextension=".csv",
            initialfile="all_semesters_gpa.csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as handle:
                handle.write(semesters_to_csv(self.semesters))
        except OSError as exc:
            self._set_feedback(f"Could not export: {exc}", error=True)
            return
        semester_count = len(self.semesters)
        semester_word = "semester" if semester_count == 1 else "semesters"
        subject_word = "subject" if total_courses == 1 else "subjects"
        self._set_feedback(
            f"Exported {semester_count} {semester_word} "
            f"({total_courses} {subject_word}) to {os.path.basename(path)}.",
            "accent",
        )
        self._update_assistant("exported")

    def _import_csv(self) -> None:
        """Import one semester's courses, or every semester from an Export all file."""
        semester = self._active_semester
        path = filedialog.askopenfilename(
            parent=self,
            title="Import CSV",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not path:
            return
        filename = os.path.basename(path)
        try:
            text = read_csv_text(path)
            imported_semesters = semesters_from_csv(text)
            imported: list[Course] = []
            if imported_semesters is None:
                imported = courses_from_csv(text)
        except (OSError, InputError) as exc:
            self._set_feedback(f"Could not import {filename}: {exc}", error=True)
            self._update_assistant("import_error")
            return
        if imported_semesters is not None:
            self._import_all_semesters(imported_semesters, filename)
            return

        replaced = len(self.courses)
        if replaced:
            old_word = "subject" if replaced == 1 else "subjects"
            new_count = len(imported)
            new_word = "subject" if new_count == 1 else "subjects"
            if not messagebox.askyesno(
                "Import CSV",
                f"Replace the {replaced} {old_word} in {semester.name} with the "
                f"{new_count} {new_word} from {filename}?\n\n"
                "You can undo this with Ctrl+Z.",
                parent=self,
            ):
                self._set_feedback(
                    "Import cancelled \u2014 nothing was changed.", "hint"
                )
                return
        if self._editing_index is not None:
            self._cancel_edit()
        count = len(imported)
        subject_word = "subject" if count == 1 else "subjects"
        self._record_undo(
            f"importing {count} {subject_word}", [], list(self.courses)
        )
        self.courses[:] = imported
        self._onboarded = True
        self._hide_welcome()
        self._refresh("imported")
        self._update_preview()
        message = f"Imported {count} {subject_word} from {filename}."
        if replaced:
            message = (
                f"Imported {count} {subject_word} from {filename} "
                f"(replaced {replaced})."
            )
        self._set_feedback(message, "accent")
        self._update_action_buttons()

    def _import_all_semesters(
        self, imported_semesters: list[Semester], filename: str
    ) -> None:
        """Replace every semester with those from an Export all CSV."""
        current_count = len(self.semesters)
        current_subjects = sum(len(s.courses) for s in self.semesters)
        new_count = len(imported_semesters)
        new_subjects = sum(len(s.courses) for s in imported_semesters)
        replace_needed = current_subjects > 0 or current_count > 1
        if replace_needed:
            old_sem_word = "semester" if current_count == 1 else "semesters"
            old_subj_word = "subject" if current_subjects == 1 else "subjects"
            new_sem_word = "semester" if new_count == 1 else "semesters"
            new_subj_word = "subject" if new_subjects == 1 else "subjects"
            if not messagebox.askyesno(
                "Import all semesters",
                f"Replace all {current_count} {old_sem_word} "
                f"({current_subjects} {old_subj_word}) with the {new_count} "
                f"{new_sem_word} ({new_subjects} {new_subj_word}) from "
                f"{filename}?\n\nYou can undo this with Ctrl+Z.",
                parent=self,
            ):
                self._set_feedback(
                    "Import cancelled \u2014 nothing was changed.", "hint"
                )
                return
        if self._editing_index is not None:
            self._cancel_edit()
        sem_word = "semester" if new_count == 1 else "semesters"
        self._record_undo(
            f"importing {new_count} {sem_word}",
            [],
            semesters_snapshot=self.semesters,
        )
        self.semesters = [
            Semester(semester.name, list(semester.courses))
            for semester in imported_semesters
        ]
        self.active_semester_index = 0
        self.courses = self.semesters[0].courses
        self._onboarded = True
        self._hide_welcome()
        self.name_var.set("")
        self.grade_var.set("")
        self.score_var.set("")
        self.credits_var.set("")
        self._sync_semester_controls()
        self._refresh("imported")
        self._update_preview()
        subj_word = "subject" if new_subjects == 1 else "subjects"
        message = (
            f"Imported {new_count} {sem_word} ({new_subjects} {subj_word}) "
            f"from {filename}."
        )
        if replace_needed:
            message = (
                f"Imported {new_count} {sem_word} ({new_subjects} {subj_word}) "
                f"from {filename} (replaced {current_count})."
            )
        self._set_feedback(message, "accent")
        self._update_action_buttons()

    def _update_action_buttons(self) -> None:
        has_courses = bool(self.courses)
        has_selection = bool(self.course_tree.selection())
        editing = self._editing_index is not None
        self.remove_button.configure(
            state="normal" if has_selection and not editing else "disabled"
        )
        self.edit_button.configure(
            state="normal" if has_selection and not editing else "disabled"
        )
        self.clear_button.configure(
            state="normal" if has_courses and not editing else "disabled"
        )
        self.undo_button.configure(
            state="normal" if self._undo_stack and not editing else "disabled"
        )
        self._update_semester_controls()


def main() -> None:
    app = GpaCalculatorApp(session_path=default_session_path())
    app.refresh_course_catalog_async()
    app.mainloop()


if __name__ == "__main__":
    main()
