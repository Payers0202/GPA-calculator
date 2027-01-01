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
import time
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
APP_VERSION = "0.9 Beta"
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
# Course catalog server (catalog_server.py). Apps load the course list from
# the hosted server by default, cache it next to the session file, and fall
# back to the cached copy and then the bundled CSV when the server is unreachable.
CATALOG_URL_ENV = "GPA_CATALOG_URL"
CATALOG_URL_FILENAME = "catalog_url.txt"
CATALOG_CACHE_FILENAME = "courses_cache.json"
DEFAULT_CATALOG_URL = "https://gpa.papersgpa.app"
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


@dataclass(frozen=True)
class CgpaPoint:
    """One plotted point: a semester's own GPA and the CGPA after it."""

    semester: str
    gpa: float | None
    cgpa: float | None


def cgpa_history(semesters: Iterable[Semester]) -> list[CgpaPoint]:
    """Return the CGPA after every semester, in order.

    Semesters without graded ECTS keep the previous CGPA (``None`` until the
    first graded semester). Their own ``gpa`` stays ``None`` because there is
    nothing to divide by yet.
    """
    history: list[CgpaPoint] = []
    total_credits = 0.0
    total_points = 0.0
    for semester in semesters:
        gpa: float | None = None
        if semester.courses:
            try:
                result = calculate_gpa(semester.courses)
            except ValueError:
                result = None
            if result is not None:
                gpa = result.gpa
                total_credits += result.total_credits
                total_points += result.total_quality_points
        cgpa = total_points / total_credits if total_credits > 0 else None
        history.append(CgpaPoint(semester.name, gpa, cgpa))
    return history


def cgpa_credit_totals(semesters: Iterable[Semester]) -> tuple[float, float]:
    """Return total graded ECTS and quality points across all semesters."""
    total_credits = 0.0
    total_points = 0.0
    for semester in semesters:
        if not semester.courses:
            continue
        try:
            result = calculate_gpa(semester.courses)
        except ValueError:
            continue
        total_credits += result.total_credits
        total_points += result.total_quality_points
    return total_credits, total_points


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


# A normal semester is usually 30 ECTS; the graph uses this to split the
# remaining ECTS into future semesters and show what to score in each one.
TYPICAL_ECTS_PER_SEMESTER = 30.0


@dataclass(frozen=True)
class ProjectedSemester:
    """CGPA after one future semester at the required average."""

    number: int
    ects: float
    cgpa: float
    required_average: float


def split_remaining_ects(
    remaining: float, per_semester: float = TYPICAL_ECTS_PER_SEMESTER
) -> list[float]:
    """Split remaining ECTS into future semesters of at most ``per_semester``."""
    if remaining <= 0 or per_semester <= 0:
        return []
    chunks: list[float] = []
    left = float(remaining)
    while left > 1e-9:
        chunk = min(float(per_semester), left)
        chunks.append(chunk)
        left -= chunk
        if left <= 1e-9:
            left = 0.0
    return chunks


def project_target_semesters(
    plan: TargetPlan, per_semester: float = TYPICAL_ECTS_PER_SEMESTER
) -> list[ProjectedSemester]:
    """Project the CGPA after each future semester at the required average.

    Only reachable plans produce points: scoring the required average in every
    future semester keeps the CGPA moving in a straight line to the target.
    """
    if (
        plan.status != TARGET_REACHABLE
        or plan.required is None
        or plan.remaining <= 0
    ):
        return []
    projected: list[ProjectedSemester] = []
    credits = plan.current_credits
    points = plan.current_points
    average = plan.required
    for number, chunk in enumerate(
        split_remaining_ects(plan.remaining, per_semester), 1
    ):
        credits += chunk
        points += average * chunk
        cgpa = points / credits if credits > 0 else 0.0
        projected.append(ProjectedSemester(number, chunk, cgpa, average))
    return projected


def describe_semester_plan(
    plan: TargetPlan, per_semester: float = TYPICAL_ECTS_PER_SEMESTER
) -> str:
    """Say what average to score each semester to reach the target CGPA."""
    if plan.status == TARGET_REACHABLE:
        assert plan.required is not None
        chunks = split_remaining_ects(plan.remaining, per_semester)
        if len(chunks) <= 1:
            return (
                f"Score a {plan.required:.2f} average in your remaining "
                f"{format_number(plan.remaining)} ECTS to reach "
                f"{plan.target:.2f}."
            )
        return (
            f"Score a {plan.required:.2f} average in each of your next "
            f"{len(chunks)} semesters ({format_number(plan.remaining)} ECTS "
            f"left) to reach {plan.target:.2f}."
        )
    return describe_target_plan(plan)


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
ASSISTANT_NAME_ZH = "论文先生"
ASSISTANT_POSE_WAVE = "wave"
ASSISTANT_POSE_TIP = "tip"
ASSISTANT_POSE_THUMBS = "thumbs"
ASSISTANT_POSE_THINK = "think"
ASSISTANT_POSE_SMUG = "smug"  # raised eyebrow, smirk and a little flame: GPA roasts
ASSISTANT_POSE_CROSS = "cross"  # arms crossed and frowning, for the secret spot
# v3.13: Mr. Papers now lives in his own window to the right of the main
# window. He is bigger and more prominent, with the speech bubble above him.
# v3.14: a slim footer inside his window holds the Asian Mode switch at the
# bottom-right, and he stays hidden by default until the user shows him.
ASSISTANT_WINDOW_WIDTH = 320  # 96-DPI pixels; scaled with the main window
ASSISTANT_CANVAS_HEIGHT = 490
ASSISTANT_FOOTER_HEIGHT = 46
ASSISTANT_MASCOT_HEIGHT = 300
ASSISTANT_WINDOW_GAP = 14
ASSISTANT_WINDOW_MARGIN = 8
ASSISTANT_TIP_PREFIX = "Tip:"
ASSISTANT_TIP_PREFIX_ZH = "提示："
ASSISTANT_VOICE_SUBDIR = ("assets", "voice")
ASSISTANT_VOICE_SUBDIR_ASIAN = ("assets", "voice_asian")
ASSISTANT_ASIAN_MODE_SOUND = ("assets", "asian_mode.wav")
ASSISTANT_STARTUP_SOUND = ("assets", "startup.wav")
ASSISTANT_STARTUP_FALLBACK_MS = 900
ASSISTANT_ASIAN_SOUND_FALLBACK_MS = 2000
ASSISTANT_STARTUP_VOICE_GAP_MS = 60
ASSISTANT_VOICE_DELAY_MS = 350
ASSISTANT_CLOSE_FALLBACK_MS = 4000
ASSISTANT_CLOSE_GRACE_MS = 250
# A small hidden spot on the mascot (his hip / crotch area, in the same local
# 210 x 240 units as the drawing). Each poke cycles through
# ASSISTANT_PRIVATE_KEYS and makes him yelp OUCH and dare you to try again.
# After the final warning the app closes once its clip finishes; one more poke
# while that countdown is running closes it at once.
ASSISTANT_PRIVATE_SPOT = (82.0, 148.0, 118.0, 192.0)
ASSISTANT_PRIVATE_KEYS = ("stop", "warning_1", "warning_2", "warning_3")

# Semester reward: when the active semester's GPA is above 3.5, a short
# clapping-cat clip plays on top of Mr. Papers with the stick-man hidden and
# every app sound silenced. It is meant as a "you finished filling it in"
# reward, so it waits for a quiet pause after the last edit and plays at most
# once per semester (until the GPA drops back to 3.5 or below). The clip is
# the user's MP4 pre-rendered to transparent PNG frames plus a WAV of its
# audio track (assets/cat_clap) so the runtime stays stdlib-only.
CAT_REWARD_SUBDIR = ("assets", "cat_clap")
CAT_REWARD_SOUND = ("assets", "cat_clap", "cat_reward.wav")
CAT_REWARD_GPA_THRESHOLD = 3.5
CAT_REWARD_MIN_COURSES = 5
CAT_REWARD_FRAME_MS = 30
CAT_REWARD_IDLE_MS = 2500
CAT_REWARD_TAG = "assistant-cat"

# CGPA graph window (96-DPI pixels; scaled with the main window).
GRAPH_WINDOW_WIDTH = 700
GRAPH_WINDOW_HEIGHT = 560
GRAPH_MIN_WIDTH = 560
GRAPH_MIN_HEIGHT = 420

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
# Course-entry reactions never turn into a GPA/CGPA verdict automatically:
# Mr. Papers keeps his GPA comments for his deliberate click tour. These
# events also avoid a verdict as their fallback when their own line was
# already said earlier in this app session.
ASSISTANT_INPUT_EVENTS = ASSISTANT_VERDICT_EVENTS | frozenset(
    {
        "first_subject",
        "zero_ects",
        "ects_error",
        "add_error",
        "catalog_pick",
        "editing",
        "edit_cancelled",
        "undo_empty",
        "cleared",
        "removed_last",
        "import_error",
    }
)
# Automatic tips are paced: after one is shown, a few more interactions are
# needed before the next one. Errors and milestone moments still react at once.
ASSISTANT_TIP_INTERVAL = 4
ASSISTANT_IMMEDIATE_TIP_EVENTS = frozenset(
    {
        "first_subject",
        "zero_ects",
        "ects_error",
        "add_error",
        "import_error",
        "undo_empty",
        "copy_empty",
        "export_empty",
        "new_semester",
        "semester_deleted",
        "welcome_done",
        "welcome_back",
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
# Verdict lines: each band uses the single line that was recorded word for
# word, so the speech bubble always matches the clip Mr. Papers plays. The
# live GPA / CGPA number stays in the main window and on the tip metadata for
# the Mandarin verdicts.
ASSISTANT_VERDICT_TEMPLATES: dict[str, tuple[str, ...]] = {
    "elite": (
        "I bet you cheated so much to get this! Legendary... or rigged.",
    ),
    "good": (
        "Nice. Now do it again without choking.",
    ),
    "mid": (
        "Average? The participation trophy is in the mail.",
    ),
    "warn": (
        "I have to laugh on this. Have you considered studying?",
    ),
    "danger": (
        "Dude I dont think you are even trying at this point",
    ),
}


@dataclass(frozen=True)
class AssistantTip:
    """One thing the stick-man can say, with the pose he strikes saying it."""

    key: str
    pose: str
    text: str
    # Live verdict details, kept separately so the English bubble can show the
    # exact recorded line while Asian Mode still builds its own verdict text.
    metric: str | None = None
    value: float | None = None
    verdict_step: int = 0


ASSISTANT_TIPS: dict[str, AssistantTip] = {
    # Contextual tips: chosen from what is currently on screen.
    "greeting": AssistantTip(
        "greeting",
        ASSISTANT_POSE_WAVE,
        "Yooooo! I'm Mister Papers, your personal GPA assistant. Add your first subject, if you can handle it ,of course.",
    ),
    "welcome_back": AssistantTip(
        "welcome_back",
        ASSISTANT_POSE_WAVE,
        "Yooooo! Welcome back! Mister Papers is here. Let's see how your GPA is doing today.",
    ),
    "ects": AssistantTip(
        "ects",
        ASSISTANT_POSE_TIP,
        "Use ECTS, not the local credit hours. One counts. Can you Guess which one?",
    ),
    "zero_ects": AssistantTip(
        "zero_ects",
        ASSISTANT_POSE_THINK,
        "zero ECTS? Bold. That subject does nothing. Fix it or keep freeloading.",
    ),
    "catalog_pick": AssistantTip(
        "catalog_pick",
        ASSISTANT_POSE_TIP,
        "Tip: the ECTS values come from a stored course list. If it's wrong, type the right one yourself.",
    ),
    "score_mode": AssistantTip(
        "score_mode",
        ASSISTANT_POSE_TIP,
        "Score mode! Give me a number out of one hundred. and I'll do the math.",
    ),
    "grade_mode": AssistantTip(
        "grade_mode",
        ASSISTANT_POSE_TIP,
        "Grade mode! Pick a letter. Or switch to score - Neither can hide your GPA.",
    ),
    "cgpa": AssistantTip(
        "cgpa",
        ASSISTANT_POSE_THUMBS,
        "Your CGPA counts every saved semester. Its literally All your mistakes, together!",
    ),
    "edit_hint": AssistantTip(
        "edit_hint",
        ASSISTANT_POSE_TIP,
        "Tip: Double-click a subject to edit. Ctrl+Z undoes your bad decisions.",
    ),
    "target_tab": AssistantTip(
        "target_tab",
        ASSISTANT_POSE_TIP,
        "Type a target GPA and remaining ECTS. and I'll tell you what you need.",
    ),
    "target_reachable": AssistantTip(
        "target_reachable",
        ASSISTANT_POSE_THUMBS,
        "You're on track for your target. Keep going - don't blow it now.",
    ),
    "target_secured": AssistantTip(
        "target_secured",
        ASSISTANT_POSE_THUMBS,
        "Target secured! Any grades left will do. Well done!",
    ),
    "target_achieved": AssistantTip(
        "target_achieved",
        ASSISTANT_POSE_THUMBS,
        "Yooooo! Target achieved! Your average already clears out. Time to show it off!!",
    ),
    "target_impossible": AssistantTip(
        "target_impossible",
        ASSISTANT_POSE_THINK,
        "That target is impossible. Lower it a little, or add more ECTS, or invent a time machine.",
    ),
    "target_not_enough": AssistantTip(
        "target_not_enough",
        ASSISTANT_POSE_THINK,
        "You're short of that target. Enter your remaining ECTS so I can fix you.",
    ),
    "target_empty": AssistantTip(
        "target_empty",
        ASSISTANT_POSE_THINK,
        "Add graded ECTS or remaining ECTS. I'll plan your target. You're welcome.",
    ),
    # Reaction tips: shown right after the user does something.
    "welcome_done": AssistantTip(
        "welcome_done",
        ASSISTANT_POSE_WAVE,
        "Yooooo! I'm Mister Papers. Add your first subject and let's see how bad it gets.",
    ),
    "first_subject": AssistantTip(
        "first_subject",
        ASSISTANT_POSE_THUMBS,
        "First subject in! Your GPA updates live. No pressure... actually, lots of pressure.",
    ),
    "added_from_list": AssistantTip(
        "added_from_list",
        ASSISTANT_POSE_THUMBS,
        "Added from the course list! Double-click it if the ECTS is wrong. I won't tell anyone.",
    ),
    "added": AssistantTip(
        "added",
        ASSISTANT_POSE_THUMBS,
        "Added! Watch your GPA and CGPA change in real time!!!",
    ),
    "code_added": AssistantTip(
        "code_added",
        ASSISTANT_POSE_THUMBS,
        "Wrong ECTS? Double-click and fix it.",
    ),
    "updated": AssistantTip(
        "updated",
        ASSISTANT_POSE_THUMBS,
        "Updated! Drumroll please!",
    ),
    "ects_edited": AssistantTip(
        "ects_edited",
        ASSISTANT_POSE_THUMBS,
        "ECTS updated! GPA recalculated. Look at you, fixing things.",
    ),
    "ects_fixed": AssistantTip(
        "ects_fixed",
        ASSISTANT_POSE_THUMBS,
        "Fixed! That subject counts now. Finally useful.",
    ),
    "editing": AssistantTip(
        "editing",
        ASSISTANT_POSE_TIP,
        "Edit the fields, then Save changes. Esc cancels. Take your time... or don't.",
    ),
    "edit_cancelled": AssistantTip(
        "edit_cancelled",
        ASSISTANT_POSE_TIP,
        "Edit cancelled. Nothing changed. Your GPA lives another day.",
    ),
    "add_error": AssistantTip(
        "add_error",
        ASSISTANT_POSE_THINK,
        "Let's fix that field, then hit Add subject. I'll wait. I'm a stick figure.",
    ),
    "ects_error": AssistantTip(
        "ects_error",
        ASSISTANT_POSE_THINK,
        "That ECTS looks wrong. Type a number like three, four point five or six. Try again.",
    ),
    "removed": AssistantTip(
        "removed",
        ASSISTANT_POSE_TIP,
        "Subject removed. Ctrl+Z undoes it. No worries, I barely judge.",
    ),
    "removed_multiple": AssistantTip(
        "removed_multiple",
        ASSISTANT_POSE_TIP,
        "Subjects removed. Ctrl+Z restores them. Disaster or genius - your call.",
    ),
    "removed_last": AssistantTip(
        "removed_last",
        ASSISTANT_POSE_WAVE,
        "Last subject gone. Add a new one when you're ready. I'll be here.",
    ),
    "cleared": AssistantTip(
        "cleared",
        ASSISTANT_POSE_TIP,
        "All cleared. Ctrl+Z restores them. Fresh start, huh?",
    ),
    "clear_cancelled": AssistantTip(
        "clear_cancelled",
        ASSISTANT_POSE_THUMBS,
        "Phew! Nothing cleared. Nice save.",
    ),
    "undo": AssistantTip(
        "undo",
        ASSISTANT_POSE_THUMBS,
        "Last change restored. I wasn't worried. Much.",
    ),
    "undo_empty": AssistantTip(
        "undo_empty",
        ASSISTANT_POSE_THINK,
        "Nothing to undo. Break something first, then try again.",
    ),
    "new_semester": AssistantTip(
        "new_semester",
        ASSISTANT_POSE_WAVE,
        "New semester! Earlier ones still count toward CGPA. Have fun.",
    ),
    "semester_renamed": AssistantTip(
        "semester_renamed",
        ASSISTANT_POSE_WAVE,
        "Semester renamed! All its subjects got the memo. Fancy.",
    ),
    "semester_deleted": AssistantTip(
        "semester_deleted",
        ASSISTANT_POSE_TIP,
        "Semester deleted. The rest still count toward CGPA. Moving on!",
    ),
    "semester_delete_cancelled": AssistantTip(
        "semester_delete_cancelled",
        ASSISTANT_POSE_THUMBS,
        "Good call! Nothing deleted. I'd high-five you, but I'm mostly lines.",
    ),
    "copied": AssistantTip(
        "copied",
        ASSISTANT_POSE_THUMBS,
        "Summary copied! Paste it with your notes. So organised.",
    ),
    "copy_empty": AssistantTip(
        "copy_empty",
        ASSISTANT_POSE_THINK,
        "Add a subject first. I can't copy an empty list... technically I can, but no.",
    ),
    "exported": AssistantTip(
        "exported",
        ASSISTANT_POSE_THUMBS,
        "CSV exported! Open it in Excel and admire your survival data.",
    ),
    "export_empty": AssistantTip(
        "export_empty",
        ASSISTANT_POSE_THINK,
        "Add a subject first, then I'll export your CSV. Try to contain yourself.",
    ),
    "imported": AssistantTip(
        "imported",
        ASSISTANT_POSE_THUMBS,
        "CSV imported! Check every ECTS before planning. Trust, but verify.",
    ),
    "import_error": AssistantTip(
        "import_error",
        ASSISTANT_POSE_THINK,
        "Couldn't read that CSV. Needs Subject, Grade, Score and ECTS columns.",
    ),
    "verdict_empty": AssistantTip(
        "verdict_empty",
        ASSISTANT_POSE_SMUG,
        "No grades yet? Add a subject so I have something to roast.",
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
    # Hidden-spot reactions: poke him there and he yelps OUCH, then dares you
    # to do it again. Every poke cycles through these; he never closes the app.
    "stop": AssistantTip(
        "stop",
        ASSISTANT_POSE_CROSS,
        "OUCH! Right in the crotch! Do it again. I dare you.",
    ),
    "warning_1": AssistantTip(
        "warning_1",
        ASSISTANT_POSE_CROSS,
        "OUCH! Again?! You've got some nerve. Go on, try it again.",
    ),
    "warning_2": AssistantTip(
        "warning_2",
        ASSISTANT_POSE_CROSS,
        "OUCH! You actually did it again. I double-dog dare you.",
    ),
    "warning_3": AssistantTip(
        "warning_3",
        ASSISTANT_POSE_CROSS,
        "OUCH! Fine, you win. Do it again, I'm not even mad.",
    ),
}

# Asian Mode: every Mr. Papers line in Mandarin Chinese (same keys/poses, so
# the optional assets/voice/<key>.wav clips keep working). The strict verdict
# below 4.00 uses its own key because Mr. Papers refuses to accept anything
# lower while Asian Mode is on.
ASSISTANT_TIPS_ZH: dict[str, str] = {
    "greeting": "哟！我是论文先生，你的绩点助手。快加第一门课，让我看看你有多能打。",
    "welcome_back": "哟！欢迎回来！论文先生还在这儿。看看你今天绩点怎么样。",
    "ects": "提示：填 ECTS，不是本地课时。填错别怪我吐槽你。",
    "zero_ects": "0 ECTS？勇。这门课废了，改不改随你。",
    "catalog_pick": "提示：ECTS 看课程列表。不对就手动改，别摆烂。",
    "score_mode": "分数模式！给我百分制分数，我来换算。别填错。",
    "grade_mode": "等级模式！选个等级，或切分数模式让我换算。",
    "cgpa": "累计绩点合并所有学期——你的黑历史，一个都跑不掉。",
    "edit_hint": "提示：双击课程编辑，Ctrl+Z 撤销。少犯点错。",
    "target_tab": "填目标绩点和剩余 ECTS，我告诉你还差多少。别做梦。",
    "target_reachable": "离目标不远了。继续，别临门一脚翻车。",
    "target_secured": "目标稳了！剩下随便考。便宜你了。",
    "target_achieved": "目标达成！算你厉害，卷王。",
    "target_impossible": "目标太离谱。降目标、补 ECTS，或者发明时光机。",
    "target_not_enough": "还差一点。填剩余 ECTS，我帮你抢救。",
    "target_empty": "填已出成绩或剩余 ECTS，我才好规划。别偷懒。",
    "welcome_done": "哟！我是论文先生。加第一门课，让我看看你的水平。",
    "first_subject": "第一门课来了！绩点实时更新。压力，现在开始。",
    "added_from_list": "从课程列表加好了！ECTS 不对就双击改。我嘴很严。",
    "added": "加好了！看着 GPA 和累计绩点跳吧，比真人秀好看。",
    "code_added": "按代码找到了！ECTS 不对就双击改。别谢我。",
    "updated": "更新了！绩点重算完毕。鼓掌吧。",
    "ects_edited": "ECTS 改了！绩点也重算了。总算干了件正事。",
    "ects_fixed": "修好了！这门课终于算数了。",
    "editing": "改字段，然后保存。Esc 取消。慢慢来，别改乱了。",
    "edit_cancelled": "取消编辑，啥也没变。你的绩点又活过一天。",
    "add_error": "把那个字段改对，再点添加课程。我很有耐心，但不多。",
    "ects_error": "ECTS 不对。填个像 3、4.5 或 6 的数字，再试一次。",
    "removed": "删了一门课。Ctrl+Z 能撤销。我假装没看见。",
    "removed_multiple": "删了好几门。Ctrl+Z 能恢复。天才还是灾难，你说了算。",
    "removed_last": "最后一门也没了。想加再加，我就在这看你。",
    "cleared": "全清空了。Ctrl+Z 能恢复。重新开始？行吧。",
    "clear_cancelled": "呼，啥也没清掉。虚惊一场。",
    "undo": "撤销成功。我刚才一点都没慌，真的。",
    "undo_empty": "没东西可撤销。先搞点破坏再来。",
    "new_semester": "新学期！旧学期照样算进累计绩点。好好表现。",
    "semester_renamed": "学期改名了！里面的课全跟着改了。挺正式。",
    "semester_deleted": "学期删了。剩下的照样算累计绩点。继续。",
    "semester_delete_cancelled": "明智！啥也没删。想击掌，可惜我只是几根线。",
    "copied": "汇总复制好了！粘贴到笔记里。真是井井有条。",
    "copy_empty": "先加门课。空列表没啥好复制的，真的。",
    "exported": "CSV 导出了！打开欣赏你的生存数据吧。",
    "export_empty": "先加门课，再导出 CSV。别急。",
    "imported": "CSV 导入了！规划前检查 ECTS。信可以，别全信。",
    "import_error": "这 CSV 读不了。要有课程、等级、分数和 ECTS 列。",
    "verdict_empty": "还没成绩？加门课，给我点吐槽素材。",
    "verdict_elite": "{metric} {value}！满分？算你狠，卷王。",
    "verdict_good": "{metric} {value}。还行，但离 4.0 还远。继续卷。",
    "verdict_mid": "{metric} {value}？低于 4.0，不接受。回去重考！",
    "verdict_warn": "{metric} {value}？低于 4.0，不接受。回去重考！",
    "verdict_danger": "{metric} {value}？低于 4.0，不接受。回去重考！",
    "verdict_strict": "{metric} {value}？低于 4.0，不接受。回去重考！",
    "stop": "哎哟！戳到要害了！有本事再来一下。",
    "warning_1": "哎哟！还敢来？我就站这，来啊。",
    "warning_2": "哎哟！你还真敢。再来，我赌你不敢。",
    "warning_3": "哎哟！行，你赢了。再来一下，我不生气。",
}

ASSISTANT_VERDICT_TEMPLATES_ZH: dict[str, tuple[str, ...]] = {
    "perfect": (
        "{metric} {value}！满分？算你狠，卷王。",
        "看看这个 {metric} {value}，4.0！论文先生勉强点头。",
        "{metric} {value}！无可挑剔。今天少吐槽你两句。",
    ),
    "strict": (
        "{metric} {value}？低于 4.0，不接受。回去重考！",
        "{metric} {value}？这分也敢拿来见我？刷到 4.0 再来。",
        "{metric} {value}。不行，绝对不行。论文先生只认满分。",
    ),
}
ASSISTANT_STRICT_KEY = "verdict_strict"

# Clicking the assistant cycles through these tips; "verdict" is resolved
# live into a GPA / CGPA roast or compliment. The greeting is not part of the
# rotation: it belongs only at the start of a session.
ASSISTANT_TOUR = ("ects", "edit_hint", "cgpa", "verdict")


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

    Each band has one line, matching its recorded voice clip word for word, so
    the speech bubble never shows a line Mr. Papers does not say. ``step`` is
    kept for compatibility. Compliments use the thumbs-up pose (and key
    ``verdict_elite`` / ``verdict_good``); roasts use the smug pose with the
    little flame (``verdict_mid`` / ``verdict_warn`` / ``verdict_danger``).
    """
    band = assistant_verdict_band(value)
    templates = ASSISTANT_VERDICT_TEMPLATES[band]
    text = templates[step % len(templates)]
    pose = (
        ASSISTANT_POSE_THUMBS
        if assistant_verdict_is_compliment(band)
        else ASSISTANT_POSE_SMUG
    )
    return f"verdict_{band}", pose, text


def assistant_verdict_zh(
    value: float, metric: str = "GPA", step: int = 0
) -> tuple[str, str, str]:
    """Asian Mode verdict: 4.00 earns praise, anything lower is refused.

    Mr. Papers in Asian Mode refuses to accept anything below a 4.00 GPA, so
    there are only two outcomes: ``verdict_elite`` (thumbs up) for a perfect
    4.00, and ``verdict_strict`` (smug roast) for every value below it.
    """
    label = "累计绩点" if str(metric).strip().upper() == "CGPA" else "绩点"
    value_text = f"{value:.2f}"
    if value >= 4.0 - 1e-9:
        key = "verdict_elite"
        pose = ASSISTANT_POSE_THUMBS
        templates = ASSISTANT_VERDICT_TEMPLATES_ZH["perfect"]
    else:
        key = ASSISTANT_STRICT_KEY
        pose = ASSISTANT_POSE_SMUG
        templates = ASSISTANT_VERDICT_TEMPLATES_ZH["strict"]
    text = templates[step % len(templates)].format(
        metric=label, value=value_text
    )
    return key, pose, text


def assistant_voice_path(key: str, asian: bool = False) -> str:
    """Where the recorded clip for a tip lives.

    English Mode uses ``assets/voice/<key>.wav``; Asian Mode uses the
    heavily accented set in ``assets/voice_asian/<key>.wav``.
    """
    subdir = ASSISTANT_VOICE_SUBDIR_ASIAN if asian else ASSISTANT_VOICE_SUBDIR
    return resource_path(os.path.join(*subdir, f"{key}.wav"))


def cat_reward_frame_paths() -> list[str]:
    """Return the pre-rendered transparent PNG frames for the GPA reward clip."""
    folder = resource_path(os.path.join(*CAT_REWARD_SUBDIR))
    try:
        names = sorted(
            name
            for name in os.listdir(folder)
            if name.startswith("frame_") and name.endswith(".png")
        )
    except OSError:
        return []
    return [os.path.join(folder, name) for name in names]


def cat_reward_sound_path() -> str:
    """The WAV soundtrack extracted from the GPA reward clip's MP4."""
    return resource_path(os.path.join(*CAT_REWARD_SOUND))


def assistant_voice_duration_ms(key: str, asian: bool = False) -> int:
    """Length of a tip clip in milliseconds, with a 4 second fallback."""
    import wave

    path = assistant_voice_path(key, asian=asian)
    try:
        with wave.open(path, "rb") as clip:
            rate = clip.getframerate()
            frames = clip.getnframes()
            if rate > 0 and frames > 0:
                return int(frames * 1000 / rate)
    except (OSError, EOFError, wave.Error):
        pass
    return ASSISTANT_CLOSE_FALLBACK_MS


def asian_mode_sound_path() -> str:
    """The ringtone played when switching into Asian Mode."""
    return resource_path(os.path.join(*ASSISTANT_ASIAN_MODE_SOUND))


def asian_mode_sound_duration_ms() -> int:
    """Length of the Asian Mode ringtone, with a fallback for a missing file."""
    import wave

    path = asian_mode_sound_path()
    try:
        with wave.open(path, "rb") as clip:
            rate = clip.getframerate()
            frames = clip.getnframes()
            if rate > 0 and frames > 0:
                return int(frames * 1000 / rate)
    except (OSError, EOFError, wave.Error):
        pass
    return ASSISTANT_ASIAN_SOUND_FALLBACK_MS


def startup_sound_path() -> str:
    """The little UI chime played once when the app first opens."""
    return resource_path(os.path.join(*ASSISTANT_STARTUP_SOUND))


def startup_sound_duration_ms() -> int:
    """Length of the launch chime, with a fallback for a missing file."""
    import wave

    path = startup_sound_path()
    try:
        with wave.open(path, "rb") as clip:
            rate = clip.getframerate()
            frames = clip.getnframes()
            if rate > 0 and frames > 0:
                return int(frames * 1000 / rate)
    except (OSError, EOFError, wave.Error):
        pass
    return ASSISTANT_STARTUP_FALLBACK_MS


# -- Asian Mode localisation -------------------------------------------------
# Asian Mode (a joke mode) switches the entire interface to Mandarin Chinese
# and makes Mr. Papers refuse to accept any GPA below 4.00. Every visible
# English string is mapped here; dynamic sentences are matched by the
# patterns below. English mode never touches this table.

ASSISTANT_NAME_ZH = "论文先生"
APP_NAME_ZH = "绩点计算器"
APP_EYEBROW_ZH = "学生成绩规划器"
APP_CREDIT_ZH = "由 Papers 开发"
APP_VERSION_TITLE_SUFFIX = f"{APP_NAME_ZH} {APP_VERSION}"

ZH_TRANSLATIONS: dict[str, str] = {
    # Header / welcome band
    "STUDENT GRADE PLANNER": APP_EYEBROW_ZH,
    "GPA Calculator": APP_NAME_ZH,
    "Theme": "主题",
    "Light": "浅色",
    "Dark": "深色",
    "WEIGHTED  \u2022  4.00 SCALE": "加权  \u2022  4.00 制",
    "Developed by Papers": APP_CREDIT_ZH,
    "Hide Mr. Papers": "隐藏论文先生",
    "Show Mr. Papers": "显示论文先生",
    "Hide Mr. Papers for a calmer calculator": "隐藏论文先生，让计算器清静一下",
    "Bring Mr. Papers back for tips and roasts": "让论文先生回来给提示和吐槽",
    "Asian Mode": "亚洲模式",
    "Asian Mode is on \u2014 click to switch back to English": "亚洲模式已开启——点击返回英文",
    "Joke mode: Mr. Papers turns Chinese and accepts nothing below a 4.00 GPA": "搞笑模式：论文先生变身中文模式，只认 4.00 绩点",
    # Semester toolbar
    "SEMESTER": "学期",
    "New semester": "新建学期",
    "Rename": "重命名",
    "Delete": "删除",
    "Previous semester  (Alt+Left)": "上一个学期  (Alt+左)",
    "Next semester  (Alt+Right)": "下一个学期  (Alt+右)",
    "Switch between your saved semesters": "在你的已保存学期之间切换",
    "Keep this semester and start a new one  (Ctrl+N)": "保留这个学期并新建一个  (Ctrl+N)",
    "Give this semester a name": "给这个学期起个名字",
    "Delete this semester and its subjects  (asks first)": "删除这个学期及其课程  (会先询问)",
    # Add card
    "Add a subject": "添加课程",
    "By grade": "按等级",
    "By score": "按分数",
    "Type or pick a letter grade (AA to FF, or NA)": "输入或选择等级（AA 到 FF，或 NA）",
    "Type a score out of 100 and it converts to a letter grade": "输入百分制分数，自动换算成等级",
    "Course (pick or type)": "课程（选择或输入）",
    "Predicted grade": "预测等级",
    "Predicted score (0\u2013100)": "预测分数（0\u2013100）",
    "ECTS value": "ECTS 学分",
    "Pick a course to fill in its ECTS, or type any name yourself": "选择课程自动填入 ECTS 学分，也可以自己输入名称",
    "Add subject": "添加课程",
    "Save changes": "保存修改",
    "Edit subject": "编辑课程",
    "Cancel edit": "取消编辑",
    "Important: Enter the ECTS value of each course, not its local credit hours.": "重要：请输入每门课的 ECTS 学分，而不是本地课时。",
    "Type or pick a predicted grade to preview it.": "输入或选择预测等级即可预览。",
    "Enter a predicted score to preview the grade.": "输入预测分数即可预览等级。",
    "Enter a score from 0 to 100 to preview the grade.": "请输入 0 到 100 之间的分数来预览等级。",
    "Type or choose a grade: AA, BA, BB, CB, CC, DC, DD, FF, or NA.": "输入或选择等级：AA、BA、BB、CB、CC、DC、DD、FF 或 NA。",
    "Counts like FF": "按 FF 计算",
    "Updated GPA": "更新后绩点",
    "Projected GPA": "预计绩点",
    # Courses card / table
    "Courses this semester": "本学期课程",
    "No subjects yet\nAdd your first subject above to see your GPA.": "还没有课程\n在上方添加第一门课程，查看你的绩点。",
    "Subject": "课程",
    "Grade": "等级",
    "ECTS": "ECTS 学分",
    "Coeff.": "系数",
    "ECTS grade": "ECTS 等级",
    "Quality pts": "质量分",
    "Clear all": "全部清空",
    "Remove selected": "删除所选",
    "Edit selected": "编辑所选",
    "Undo": "撤销",
    "Click Mr. Papers for another tip": "点击论文先生看下一条提示",
    # Result card
    "PREDICTED SEMESTER GPA": "预测本学期绩点",
    "4.00 scale": "4.00 制",
    "TOTAL ECTS": "ECTS 总学分",
    "QUALITY POINTS": "质量分",
    "Copy summary": "复制汇总",
    "Export CSV": "导出 CSV",
    "Import CSV": "导入 CSV",
    "Export all": "全部导出",
    "Copy this semester's subjects and GPA as text": "把本学期课程和绩点复制为文本",
    "Save this semester's subjects and grades as a CSV file": "把本学期课程和成绩保存为 CSV 文件",
    "Load subjects and grades from a CSV file into this semester": "从 CSV 文件把课程和成绩导入本学期",
    "Save every semester and its subjects as one CSV file": "把所有学期及其课程保存为一个 CSV 文件",
    "CUMULATIVE GPA": "累计绩点",
    "Start a new semester to see your CGPA.": "新建一个学期后即可查看累计绩点。",
    "Add at least one subject with ECTS above 0 to combine.": "至少添加一门 ECTS 大于 0 的课程才能合并计算。",
    # CGPA graph window
    "CGPA graph": "累计绩点图表",
    "Show your CGPA after every semester and the dotted line to your desired final CGPA": "查看每学期后的累计绩点，以及通往期望最终绩点的虚线预测",
    "CGPA progress": "累计绩点走势",
    "Your CGPA after every semester, plus a dotted projection toward your desired final CGPA.": "每个学期结束后的累计绩点，以及通往你期望最终绩点的虚线预测。",
    "CGPA after every semester": "每学期后的累计绩点",
    "Dotted line to your target": "通往目标绩点的虚线",
    "Desired final CGPA": "期望最终绩点",
    "ECTS left": "剩余 ECTS",
    "Semester": "学期",
    "Update projection": "更新预测线",
    "Usually 30 ECTS per semester.": "通常每学期有 30 ECTS 学分。",
    "Set a desired CGPA to see the dotted projection.": "设置期望绩点以查看虚线预测。",
    "No graded semesters yet \u2014 add grades to see your CGPA.": "还没有已评分的学期——添加成绩后即可查看累计绩点。",
    "Target": "目标",
    "Projected": "预测",
    "Dotted projection toward your target:": "通往目标绩点的虚线预测：",
    # Grading scale / target planner card
    "Grading scale": "评分标准",
    "Target GPA": "目标绩点",
    "4.00 = highest": "4.00 = 最高",
    "Plan ahead": "提前规划",
    "Score": "分数",
    "Coefficient": "系数",
    "ECTS Grade": "ECTS 等级",
    "No score": "无分数",
    "49 & below": "49 及以下",
    "GPA = quality points \u00f7 ECTS. 0-ECTS subjects don't count.\n"
    "Use the ECTS value of each course, never local credit hours.\n"
    "A decimal score between two bands uses the lower band.\n"
    "NA (not assessed) counts exactly like FF.": "绩点 = 质量分 \u00f7 ECTS。0 ECTS 的课程不计入。\n"
    "请使用每门课的 ECTS 学分，不要用本地课时。\n"
    "两个等级之间的分数按较低等级计算。\n"
    "NA（未考核）与 FF 计算方式完全相同。",
    "TARGET GPA (0.00\u20134.00)": "目标绩点（0.00\u20134.00）",
    "ECTS LEFT TO GRADE": "待出成绩的 ECTS",
    "The GPA you are aiming for, between 0.00 and 4.00": "你希望达到的绩点，范围 0.00 到 4.00",
    "ECTS of courses you have not graded yet": "还没出成绩的课程的 ECTS 学分",
    "TRY": "试试",
    "Clear": "清除",
    "THIS SEMESTER": "本学期",
    "ALL SEMESTERS \u00b7 CGPA": "所有学期 \u00b7 累计绩点",
    "Remaining ECTS = the courses you haven't graded yet.": "剩余 ECTS = 还没出成绩的课程。",
    "Planned with ECTS values, never local credit hours.": "按 ECTS 学分规划，不使用本地课时。",
    "Add graded ECTS or remaining ECTS to plan.": "添加已出成绩或剩余 ECTS 后开始规划。",
    "Enter a target GPA from 0.00 to 4.00.": "请输入 0.00 到 4.00 之间的目标绩点。",
    "Type a target GPA and the ECTS you still have to grade.": "输入目标绩点和还要出成绩的 ECTS 学分。",
    "Fix the highlighted box above to see your plan.": "修正上方标红的输入框后查看规划。",
    "average needed": "所需平均分",
    "you've already secured it": "已经稳拿",
    "No plan yet": "还没有规划",
    "Any grades": "任何成绩都行",
    "Not reachable": "无法达到",
    "Reached": "已达成",
    "ON TRACK": "进展顺利",
    "SECURED": "稳了",
    "OUT OF REACH": "遥不可及",
    "TARGET MET": "目标达成",
    "Target GPA": "目标绩点",
    # Welcome screen
    "WELCOME": "欢迎",
    "Start your first semester\nwith confidence.": "自信开启你的\n第一个学期。",
    "This calculator turns your predicted grades or scores into a semester GPA, and remembers every semester you add so your cumulative GPA is always up to date.": "这个计算器会把你的预测等级或分数换算成本学期绩点，并记住你添加的每个学期，让累计绩点始终保持最新。",
    "Add your subjects": "添加你的课程",
    "Pick a grade or type a score, enter the course's ECTS value, and see the quality points instantly.": "选择等级或输入分数，填入课程的 ECTS 学分，立刻看到质量分。",
    "Watch your GPA update live": "实时查看绩点变化",
    "Your semester GPA and cumulative GPA recalculate after every change.": "每次修改后，本学期绩点和累计绩点都会自动重新计算。",
    "Start the next semester": "开启下一个学期",
    "Click New semester when you are done. Earlier semesters stay saved and count toward your CGPA.": "完成后点击“新建学期”。之前的学期会保留并计入累计绩点。",
    "Press Enter to begin  \u00b7  Everything is saved on this PC.": "按 Enter 开始  \u00b7  所有数据都保存在这台电脑上。",
    "STARTER PREVIEW": "新手预览",
    "Illustrative data": "示例数据",
    "Your semester at a glance": "你的学期一览",
    "CUMULATIVE GPA  \u00b7  3 SEMESTERS": "累计绩点  \u00b7  3 个学期",
    "SUBJECT": "课程",
    "GRADE": "等级",
    "PTS": "质量分",
    "Calculus": "微积分",
    "Physics": "物理",
    "Technical Writing": "科技写作",
    "TOTAL": "总计",
    "9 ECTS  \u00b7  32.00 pts": "9 ECTS  \u00b7  32.00 分",
    "REMEMBERED SEMESTERS": "已记住的学期",
    "1st Semester": "第1学期",
    "2nd Semester": "第2学期",
    "3rd Semester": "第3学期",
    "3.83  \u00b7  30 ECTS": "3.83  \u00b7  30 ECTS 学分",
    "3.95  \u00b7  30 ECTS": "3.95  \u00b7  30 ECTS 学分",
    "3.56  \u00b7  in progress": "3.56  \u00b7  进行中",
    "A preview of the main screen. Your own semesters start empty \u2014 you will add the first subject.": "主界面预览。你自己的学期一开始是空的——第一门课由你来添加。",
    # Dialogs, validation and feedback
    "Rename semester": "重命名学期",
    "Semester name:": "学期名称：",
    "Semester name cannot be empty.": "学期名称不能为空。",
    "Delete semester": "删除学期",
    "Clear all subjects": "清空所有课程",
    "Import all semesters": "导入所有学期",
    "CSV files": "CSV 文件",
    "All files": "所有文件",
    "Look at that": "看看这个",
    "Target GPA is required.": "请输入目标绩点。",
    "Target GPA must be a number.": "目标绩点必须是数字。",
    "Target GPA must be between 0 and 4.": "目标绩点必须在 0 到 4 之间。",
    "Remaining ECTS is required.": "请输入剩余 ECTS。",
    "Remaining ECTS must be a number.": "剩余 ECTS 必须是数字。",
    "Remaining ECTS cannot be negative.": "剩余 ECTS 不能为负数。",
    "Remaining ECTS cannot exceed 1000.": "剩余 ECTS 不能超过 1000。",
    "Predicted score is required.": "请输入预测分数。",
    "Predicted score must be a number.": "预测分数必须是数字。",
    "Predicted score must be between 0 and 100.": "预测分数必须在 0 到 100 之间。",
    "Predicted grade is required.": "请输入预测等级。",
    "ECTS value is required.": "请输入 ECTS 学分。",
    "ECTS value must be a number.": "ECTS 学分必须是数字。",
    "ECTS value cannot be negative.": "ECTS 学分不能为负数。",
    "ECTS value cannot exceed 30 for one subject.": "一门课的 ECTS 学分不能超过 30。",
    "Semester name must be 40 characters or fewer.": "学期名称不能超过 40 个字符。",
    "Subject name must be 90 characters or fewer.": "课程名称不能超过 90 个字符。",
    "The CSV file is empty.": "CSV 文件是空的。",
    "A grade or score is required.": "需要等级或分数。",
    "No subjects were found in the CSV file.": "CSV 文件中没有找到课程。",
    "The file is not readable text.": "文件不是可读文本。",
    "Add at least one subject before copying a summary.": "复制汇总前请至少添加一门课程。",
    "Could not access the clipboard.": "无法访问剪贴板。",
    "Summary copied to the clipboard.": "汇总已复制到剪贴板。",
    "Add at least one subject before exporting.": "导出前请至少添加一门课程。",
    "Could not access the clipboard": "无法访问剪贴板",
    "You have no ECTS left to grade.": "你已经没有待出成绩的 ECTS 了。",
    "Enter the ECTS you still have to grade to close the gap.": "输入还要出成绩的 ECTS 来缩小差距。",
    "Add graded ECTS or remaining ECTS to plan.": "添加已出成绩或剩余 ECTS 后开始规划。",
    "No subjects were found in the CSV file.": "CSV 文件中没有找到课程。",
}

# Dynamic English sentences -> Mandarin. Each pattern uses named groups and
# the replacement is formatted with them. Order matters: more specific first.
ZH_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern), replacement)
    for pattern, replacement in (
        (
            r"^Predicted grade: (?P<grade>[A-Z]+) \((?P<coeff>[\d.]+)\)$",
            "预测等级：{grade}（{coeff}）",
        ),
        (
            r"^ECTS: (?P<ects>.+)$",
            "ECTS：{ects}",
        ),
        (
            r"^ECTS (?P<ects>.+)$",
            "ECTS {ects}",
        ),
        (
            r"^Grade (?P<grade>[A-Z]+) \((?P<coeff>[\d.]+)\)$",
            "等级 {grade}（{coeff}）",
        ),
        (
            r"^Added!  Grade (?P<grade>[A-Z]+) \((?P<coeff>[\d.]+)\)$",
            "已添加！等级 {grade}（{coeff}）",
        ),
        (
            r"^Updated (?P<name>.+?)!  Grade (?P<grade>[A-Z]+) \((?P<coeff>[\d.]+)\)$",
            "已更新 {name}！等级 {grade}（{coeff}）",
        ),
        (
            r"^Projected GPA: (?P<value>[\d.]+)$",
            "预计绩点：{value}",
        ),
        (
            r"^Updated GPA: (?P<value>[\d.]+)$",
            "更新后绩点：{value}",
        ),
        (
            r"^0 ECTS \u2192 no GPA change$",
            "0 ECTS \u2192 绩点不变",
        ),
        (
            r"^(?P<credits>.+?) ECTS \u2192 (?P<points>[\d.]+) quality pts$",
            "{credits} ECTS \u2192 {points} 质量分",
        ),
        (
            r"^Score: (?P<score>.+)$",
            "分数：{score}",
        ),
        (
            r"^(?P<grade>[A-Z]+) \((?P<score>[\d.]+)% score\)$",
            "{grade}（{score}% 分数）",
        ),
        (
            r"^(?P<n>\d+) subjects?$",
            "{n} 门课程",
        ),
        (
            r"^All (?P<count>\d+) semesters \u00b7 (?P<ects>.+?) ECTS$",
            "全部 {count} 个学期 \u00b7 {ects} ECTS",
        ),
        (
            r"^Started (?P<name>.+)\. Add your first subject below\.$",
            "已开始{name}。在下面添加你的第一门课程。",
        ),
        (
            r"^Renamed semester to (?P<name>.+)\.$",
            "学期已重命名为 {name}。",
        ),
        (
            r"^Another semester is already called \u201c(?P<name>.+)\u201d\.$",
            "已经有另一个学期叫“{name}”了。",
        ),
        (
            r"^Add a subject to (?P<name>.+) first \u2014 then you can start the next semester\.$",
            "先给{name}添加一门课程，然后才能开启下一个学期。",
        ),
        (
            r"^Deleted (?P<name>.+)\.$",
            "已删除 {name}。",
        ),
        (
            r"^Delete \u201c(?P<name>.*)\u201d(?P<detail>.*)\?\nThis cannot be undone\.$",
            "确定删除“{name}”{detail}吗？\n此操作无法撤销。",
        ),
        (
            r"^ and its (?P<count>\d+) subjects?$",
            "及其 {count} 门课程",
        ),
        (
            r"^Remove all (?P<count>\d+) subjects? from this semester\?$",
            "确定从本学期删除全部 {count} 门课程吗？",
        ),
        (
            r"^Cleared (?P<count>\d+) subjects?\. Press Undo to restore\.$",
            "已清空 {count} 门课程。按撤销可以恢复。",
        ),
        (
            r"^Editing \u201c(?P<name>.*)\u201d\. Press Esc to cancel\.$",
            "正在编辑“{name}”。按 Esc 取消。",
        ),
        (
            r"^Updated (?P<name>.+?)! 0 ECTS \u2014 this subject does not affect your GPA\.$",
            "已更新 {name}！0 ECTS——这门课不会影响你的绩点。",
        ),
        (
            r"^Updated (?P<name>.+?)!  Grade (?P<grade>[A-Z]+) \((?P<coeff>[\d.]+)\)  \u2022  ECTS (?P<ects>.+)$",
            "已更新 {name}！等级 {grade}（{coeff}）  \u2022  ECTS {ects}",
        ),
        (
            r"^Added! 0 ECTS \u2014 this subject does not affect your GPA\.$",
            "已添加！0 ECTS——这门课不会影响你的绩点。",
        ),
        (
            r"^Added!  Grade (?P<grade>[A-Z]+) \((?P<coeff>[\d.]+)\)  \u2022  ECTS (?P<ects>.+)$",
            "已添加！等级 {grade}（{coeff}）  \u2022  ECTS {ects}",
        ),
        (
            r"^Removed (?P<desc>.+)\. Press Undo to restore\.$",
            "已删除{desc}。按撤销可以恢复。",
        ),
        (
            r"^Undid (?P<desc>.+)\.$",
            "已撤销：{desc}。",
        ),
        (
            r"^removing (?P<count>\d+) subjects?$",
            "{count} 门课程",
        ),
        (
            r"^removing (?P<name>.+)$",
            "课程 {name}",
        ),
        (
            r"^clearing (?P<count>\d+) subjects?$",
            "{count} 门课程",
        ),
        (
            r"^editing (?P<name>.+)$",
            "编辑 {name}",
        ),
        (
            r"^importing (?P<count>\d+) subjects?$",
            "导入 {count} 门课程",
        ),
        (
            r"^importing (?P<count>\d+) semesters?$",
            "导入 {count} 个学期",
        ),
        (
            r"^  \u2022  0 ECTS \u2192 no GPA change$",
            "  \u2022  0 ECTS \u2192 绩点不变",
        ),
        (
            r"^  \u2022  (?P<credits>.+?) ECTS \u2192 (?P<points>[\d.]+) quality pts$",
            "  \u2022  {credits} ECTS \u2192 {points} 质量分",
        ),
        (
            r"^Export all semesters as CSV$",
            "将所有学期导出为 CSV",
        ),
        (
            r"^Export (?P<name>.+) as CSV$",
            "将 {name} 导出为 CSV",
        ),
        (
            r"^Could not export: (?P<reason>.+)$",
            "导出失败：{reason}",
        ),
        (
            r"^Exported (?P<count>\d+) subjects? to (?P<file>.+)\.$",
            "已导出 {count} 门课程到 {file}。",
        ),
        (
            r"^Exported (?P<sc>\d+) semesters? \((?P<tc>\d+) subjects?\) to (?P<file>.+)\.$",
            "已导出 {sc} 个学期（{tc} 门课程）到 {file}。",
        ),
        (
            r"^Could not import (?P<file>.+?): (?P<reason>.+)$",
            "导入 {file} 失败：{reason}",
        ),
        (
            r"^Imported (?P<count>\d+) subjects? from (?P<file>.+) \(replaced (?P<old>\d+)\)\.$",
            "已从 {file} 导入 {count} 门课程（替换了 {old} 门）。",
        ),
        (
            r"^Imported (?P<count>\d+) subjects? from (?P<file>.+)\.$",
            "已从 {file} 导入 {count} 门课程。",
        ),
        (
            r"^Imported (?P<nc>\d+) semesters? \((?P<ns>\d+) subjects?\) from (?P<file>.+) \(replaced (?P<old>\d+)\)\.$",
            "已从 {file} 导入 {nc} 个学期（{ns} 门课程，替换了 {old} 个）。",
        ),
        (
            r"^Imported (?P<nc>\d+) semesters? \((?P<ns>\d+) subjects?\) from (?P<file>.+)\.$",
            "已从 {file} 导入 {nc} 个学期（{ns} 门课程）。",
        ),
        (
            r"^Replace the (?P<old>\d+) subjects? in (?P<sem>.+) with the (?P<new>\d+) subjects? from (?P<file>.+)\?\n\nYou can undo this with Ctrl\+Z\.$",
            "确定用 {file} 中的 {new} 门课程替换 {sem} 里现有的 {old} 门课程吗？\n\n可以用 Ctrl+Z 撤销。",
        ),
        (
            r"^Replace all (?P<cc>\d+) semesters? \((?P<cs>\d+) subjects?\) with the (?P<nc>\d+) semesters? \((?P<ns>\d+) subjects?\) from (?P<file>.+)\?\n\nYou can undo this with Ctrl\+Z\.$",
            "确定用 {file} 中的 {nc} 个学期（{ns} 门课程）替换现有的全部 {cc} 个学期（{cs} 门课程）吗？\n\n可以用 Ctrl+Z 撤销。",
        ),
        (
            r"^Import cancelled \u2014 nothing was changed\.$",
            "已取消导入——没有任何改动。",
        ),
        (
            r"^Import CSV$",
            "导入 CSV",
        ),
        (
            r"^Start with my (?P<name>.+)$",
            "从我的{name}开始",
        ),
        # Target planner sentences (describe_target_plan / hero / tile)
        (
            r"^Target (?P<t>[\d.]+) is already secured \u2014 any grades will do\.$",
            "目标 {t} 已经稳了——之后什么成绩都行。",
        ),
        (
            r"^Need a (?P<r>[\d.]+) average in your remaining (?P<e>.+?) ECTS to reach (?P<t>[\d.]+)\.$",
            "剩余 {e} ECTS 需要平均 {r} 才能达到 {t}。",
        ),
        (
            r"^Not reachable in (?P<e>.+?) ECTS \u2014 best possible is (?P<m>[\d.]+)\.$",
            "{e} ECTS 内无法达到——最高只能到 {m}。",
        ),
        (
            r"^Target reached \u2014 your average is (?P<a>[\d.]+)\.$",
            "目标已达成——你的平均分是 {a}。",
        ),
        (
            r"^You are at (?P<a>[\d.]+), (?P<g>[\d.]+) short of (?P<t>[\d.]+)\. Enter your remaining ECTS\.$",
            "你目前是 {a}，距离 {t} 还差 {g}。请输入剩余 ECTS。",
        ),
        (
            r"^best possible is (?P<v>[\d.]+)$",
            "最高只能到 {v}",
        ),
        (
            r"^your average is (?P<v>[\d.]+)$",
            "当前平均分 {v}",
        ),
        (
            r"^(?P<gap>[\d.]+) SHORT$",
            "还差 {gap}",
        ),
        (
            r"^(?P<gap>[\d.]+) short$",
            "还差 {gap}",
        ),
        (
            r"^in your remaining (?P<e>.+?) ECTS to reach your (?P<t>[\d.]+) target\.$",
            "在剩余 {e} ECTS 中达到你的目标 {t}。",
        ),
        (
            r"^even the lowest grades in your remaining (?P<e>.+?) ECTS keep you at (?P<t>[\d.]+) or above\.$",
            "即使剩余 {e} ECTS 全拿最低分，也能保持在 {t} 以上。",
        ),
        (
            r"^even straight A's in your remaining (?P<e>.+?) ECTS\.$",
            "即使剩余 {e} ECTS 全拿 A 也不够。",
        ),
        # CSV validation messages
        (
            r"^The CSV header must include Subject, Grade \(or Score\) and ECTS\. Missing: (?P<missing>.+)\.$",
            "CSV 表头必须包含课程、等级（或分数）和 ECTS。缺少：{missing}。",
        ),
        (
            r"^Row (?P<row>\d+) needs a subject name\.$",
            "第 {row} 行需要课程名称。",
        ),
        (
            r"^Row (?P<row>\d+) needs a semester name\.$",
            "第 {row} 行需要学期名称。",
        ),
        (
            r"^Row (?P<row>\d+): (?P<msg>.+)$",
            "第 {row} 行：{msg}",
        ),
        # CGPA graph per-semester advice
        (
            r"^Score a (?P<avg>[\d.]+) average in your remaining (?P<ects>.+?) ECTS to reach (?P<target>[\d.]+)\.$",
            "在剩余 {ects} ECTS 中保持 {avg} 的平均分，即可达到 {target}。",
        ),
        (
            r"^Score a (?P<avg>[\d.]+) average in each of your next (?P<count>\d+) semesters \((?P<ects>.+?) ECTS left\) to reach (?P<target>[\d.]+)\.$",
            "接下来 {count} 个学期（剩余 {ects} ECTS）每学期保持 {avg} 的平均分，即可达到 {target}。",
        ),
        # Internal error messages, just in case
        (
            r"^Unknown theme: (?P<name>.+)$",
            "未知主题：{name}",
        ),
    )
)


def _localize_semester_name(text: str) -> str:
    """Translate a default semester name; keep custom names as typed."""
    match = re.match(r"^(\d+)(?:st|nd|rd|th) Semester$", text)
    if match:
        return f"第{match.group(1)}学期"
    return text


def localize_zh(text: str) -> str:
    """Translate an English UI string to Mandarin for Asian Mode."""
    if not text:
        return text
    if text in ZH_TRANSLATIONS:
        return ZH_TRANSLATIONS[text]
    # Pattern groups that include a fixed suffix need a small pre-pass.
    match = re.match(
        r"^(\d+) semesters? \u00b7 (.+?) ECTS(?: \u00b7 CGPA ([\d.]+))?$", text
    )
    if match:
        count, ects, cgpa = match.groups()
        out = f"{count} 个学期 \u00b7 {ects} ECTS"
        if cgpa:
            out += f" \u00b7 累计绩点 {cgpa}"
        return out
    semester_name = _localize_semester_name(text)
    if semester_name != text:
        return semester_name
    # Compound sentences (grade preview, feedback lines) use a bullet
    # separator: translate each piece, then put them back together.
    if "  \u2022  " in text:
        pieces = text.split("  \u2022  ")
        translated = [localize_zh(piece) for piece in pieces]
        if translated != pieces:
            return "  \u2022  ".join(translated)
    for pattern, replacement in ZH_PATTERNS:
        match = pattern.match(text)
        if match:
            values: dict[str, str] = {}
            for key, value in match.groupdict().items():
                if value is None:
                    continue
                if key in ("desc", "detail", "msg", "reason"):
                    values[key] = localize_zh(value)
                elif key in ("name", "sem"):
                    # Course and semester names stay as the user typed them;
                    # only default ordinal semester names are translated.
                    values[key] = _localize_semester_name(value)
                else:
                    values[key] = value
            try:
                return replacement.format(**values)
            except (KeyError, IndexError):
                return replacement
    return text


def format_summary_zh(courses: Iterable[Course]) -> str:
    """Mandarin version of the clipboard summary used in Asian Mode."""
    course_list = list(courses)
    lines = ["绩点计算器 - 学期汇总", ""]
    for index, course in enumerate(course_list, 1):
        grade = course.grade
        if course.score is not None:
            grade = f"{course.grade}（{format_number(course.score, 10)}% 分数）"
        lines.append(
            f"{index}. {course.name} \u2014 {grade} \u2014 "
            f"{format_number(course.credits)} ECTS \u2014 "
            f"{course.quality_points:.2f} 质量分"
        )
    try:
        result = calculate_gpa(course_list)
    except ValueError:
        lines.extend(["", "还没有绩点：请添加至少一门 ECTS 大于 0 的课程。"])
        return "\n".join(lines)
    lines.extend(
        [
            "",
            f"ECTS 总学分：{format_number(result.total_credits)}",
            f"质量分：{result.total_quality_points:.2f}",
            f"预测绩点：{result.gpa:.2f} / 4.00",
        ]
    )
    return "\n".join(lines)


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
        self.english_text = text
        self.text = app._localize(text)
        self._job: str | None = None
        self._window: tk.Toplevel | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._on_destroy, add="+")

    def set_english_text(self, text: str) -> None:
        self.english_text = text
        self.text = self.app._localize(text)

    def refresh_language(self) -> None:
        self.text = self.app._localize(self.english_text)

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


class CgpaGraphWindow(tk.Toplevel):
    """Separate window plotting CGPA after every semester.

    The solid line joins the CGPA after each saved semester. A dotted line
    projects from the latest CGPA toward the desired final CGPA entered in the
    Target GPA planner (or in this window's own box).
    """

    def __init__(self, app: "GpaCalculatorApp") -> None:
        super().__init__(app)
        self.app = app
        self._draw_job: str | None = None
        self._last_draw: dict[str, Any] = {}
        self.withdraw()
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.desired_var = tk.StringVar(self)
        self.remaining_var = tk.StringVar(self)
        px = app.px

        self._outer = tk.Frame(self, bd=0)
        self._outer.pack(fill="both", expand=True, padx=px(18), pady=px(16))
        self._title_label = tk.Label(
            self._outer, font=(FONT, 15, "bold"), anchor="w", justify="left"
        )
        self._title_label.pack(fill="x")
        self._subtitle_label = tk.Label(
            self._outer,
            font=(FONT, 9),
            anchor="w",
            justify="left",
            wraplength=px(640),
        )
        self._subtitle_label.pack(fill="x", pady=(px(4), px(10)))

        self._chart_card = tk.Frame(self._outer, bd=0, highlightthickness=1)
        self._chart_card.pack(fill="both", expand=True, pady=0)
        self.canvas = tk.Canvas(
            self._chart_card,
            width=px(640),
            height=px(320),
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True, padx=px(8), pady=px(8))
        self.canvas.bind("<Configure>", self._on_canvas_configure)

        self._footer = tk.Frame(self._outer, bd=0)
        self._footer.pack(fill="x", pady=(px(12), 0))
        self._desired_label = tk.Label(
            self._footer, font=(FONT, 9, "bold"), anchor="w"
        )
        self._desired_label.pack(side="left")
        self.apply_button = ttk.Button(
            self._footer,
            text="Update projection",
            style="Accent.TButton",
            command=self._apply_desired,
            cursor="hand2",
        )
        self.apply_button.pack(side="right")
        self.desired_entry = ttk.Entry(
            self._footer,
            textvariable=self.desired_var,
            width=8,
            style="TEntry",
        )
        self.desired_entry.pack(side="left", padx=(px(8), px(8)))
        self.desired_entry.bind("<Return>", self._on_desired_return)
        self._remaining_label = tk.Label(
            self._footer, font=(FONT, 9, "bold"), anchor="w"
        )
        self._remaining_label.pack(side="left", padx=(px(6), 0))
        self.remaining_entry = ttk.Entry(
            self._footer,
            textvariable=self.remaining_var,
            width=6,
            style="TEntry",
        )
        self.remaining_entry.pack(side="left", padx=(px(8), 0))
        self.remaining_entry.bind("<Return>", self._on_desired_return)
        self._advice_label = tk.Label(
            self._outer,
            font=(FONT, 10, "bold"),
            anchor="w",
            justify="left",
            wraplength=px(640),
        )
        self._advice_label.pack(fill="x", pady=(px(10), 0))
        self._hint_label = tk.Label(
            self._outer,
            font=(FONT, 8),
            anchor="w",
            justify="left",
            wraplength=px(640),
        )
        self._hint_label.pack(fill="x", pady=(px(4), 0))
        self._note_label = tk.Label(
            self._outer,
            font=(FONT, 8),
            anchor="w",
            justify="left",
            wraplength=px(640),
        )
        self._note_label.pack(fill="x", pady=(px(3), 0))

        self._place_window()
        self._apply_theme()
        self.refresh()
        self.deiconify()
        try:
            self.lift()
            self.focus_set()
        except tk.TclError:
            pass

    def _place_window(self) -> None:
        px = self.app.px
        width = px(GRAPH_WINDOW_WIDTH)
        height = px(GRAPH_WINDOW_HEIGHT)
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        width = min(width, max(px(320), screen_w - px(40)))
        height = min(height, max(px(300), screen_h - px(60)))
        try:
            app_w = self.app.winfo_width()
            app_h = self.app.winfo_height()
            if app_w > 1 and app_h > 1:
                x = self.app.winfo_rootx() + (app_w - width) // 2
                y = self.app.winfo_rooty() + (app_h - height) // 2
            else:
                x = (screen_w - width) // 2
                y = (screen_h - height) // 2
        except tk.TclError:
            x = (screen_w - width) // 2
            y = (screen_h - height) // 2
        x = max(0, min(x, max(0, screen_w - width)))
        y = max(0, min(y, max(0, screen_h - height)))
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(px(GRAPH_MIN_WIDTH), px(GRAPH_MIN_HEIGHT))

    def _apply_theme(self) -> None:
        theme = self.app.theme
        self.configure(bg=theme.bg)
        for widget in (self._outer, self._footer):
            widget.configure(bg=theme.bg)
        self._title_label.configure(bg=theme.bg, fg=theme.ink)
        self._subtitle_label.configure(bg=theme.bg, fg=theme.muted)
        self._chart_card.configure(
            bg=theme.card,
            highlightbackground=theme.border,
            highlightcolor=theme.border,
        )
        self.canvas.configure(bg=theme.card)
        self._desired_label.configure(bg=theme.bg, fg=theme.ink)
        self._remaining_label.configure(bg=theme.bg, fg=theme.ink)
        self._advice_label.configure(bg=theme.bg, fg=theme.ink)
        self._hint_label.configure(bg=theme.bg, fg=theme.muted)
        self._note_label.configure(bg=theme.bg, fg=theme.muted)

    def refresh(self) -> None:
        """Repaint text, theme, synced target box and chart."""
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        localize = self.app._localize
        self.title(localize("CGPA graph"))
        self._title_label.configure(text=localize("CGPA progress"))
        self._subtitle_label.configure(
            text=localize(
                "Your CGPA after every semester, plus a dotted projection "
                "toward your desired final CGPA."
            )
        )
        self._desired_label.configure(text=localize("Desired final CGPA"))
        self._remaining_label.configure(text=localize("ECTS left"))
        self.apply_button.configure(text=localize("Update projection"))
        self._note_label.configure(
            text=localize("Usually 30 ECTS per semester.")
        )
        self._apply_theme()
        raw = self.app.target_gpa_var.get().strip()
        raw_remaining = self.app.target_remaining_ects_var.get().strip()
        try:
            focused_widget = self.focus_get()
        except (KeyError, tk.TclError):
            focused_widget = None
        if (
            focused_widget is not self.desired_entry
            and self.desired_var.get().strip() != raw
        ):
            self.desired_var.set(raw)
        if (
            focused_widget is not self.remaining_entry
            and self.remaining_var.get().strip() != raw_remaining
        ):
            self.remaining_var.set(raw_remaining)
        self._update_hint()
        self._update_advice()
        self._draw()

    def _update_hint(self) -> None:
        app = self.app
        raw = app.target_gpa_var.get().strip()
        if not raw:
            text = app._localize(
                "Set a desired CGPA to see the dotted projection."
            )
            color = app.theme.muted
        else:
            try:
                target = parse_target_gpa(raw)
            except InputError as exc:
                text = app._localize(str(exc))
                color = app.theme.danger_text
            else:
                text = (
                    f"{app._localize('Dotted projection toward your target:')} "
                    f"{target:.2f}"
                )
                remaining_raw = app.target_remaining_ects_var.get().strip()
                try:
                    remaining = (
                        parse_remaining_ects(remaining_raw)
                        if remaining_raw
                        else 0.0
                    )
                except InputError as exc:
                    text = app._localize(str(exc))
                    color = app.theme.danger_text
                else:
                    if remaining > 0:
                        text += f" \u00b7 {format_number(remaining)} ECTS"
                    color = app.theme.muted
        try:
            self._hint_label.configure(text=text, fg=color)
        except tk.TclError:
            pass

    def _current_plan(self) -> TargetPlan | None:
        """Return the CGPA target plan for the current planner values."""
        app = self.app
        raw_target = app.target_gpa_var.get().strip()
        if not raw_target:
            return None
        try:
            target = parse_target_gpa(raw_target)
        except InputError:
            return None
        raw_remaining = app.target_remaining_ects_var.get().strip()
        try:
            remaining = (
                parse_remaining_ects(raw_remaining) if raw_remaining else 0.0
            )
        except InputError:
            return None
        credits, points = cgpa_credit_totals(app.semesters)
        return plan_target_gpa(target, credits, points, remaining)

    def _update_advice(self) -> None:
        """Show the average to score each semester to reach the target."""
        app = self.app
        plan = self._current_plan()
        if plan is None:
            text = ""
            color = app.theme.muted
        else:
            text = app._localize(describe_semester_plan(plan))
            if plan.status in (
                TARGET_REACHABLE,
                TARGET_SECURED,
                TARGET_ACHIEVED,
            ):
                color = app.theme.accent_text
            elif plan.status == TARGET_IMPOSSIBLE:
                color = app.theme.danger_text
            else:
                color = app.theme.muted
        try:
            self._advice_label.configure(text=text, fg=color)
        except tk.TclError:
            pass

    def _on_desired_return(self, _event: object | None = None) -> str:
        self._apply_desired()
        return "break"

    def _apply_desired(self) -> None:
        """Apply both graph boxes to the planner and redraw the projection."""
        raw_target = self.desired_var.get().strip()
        raw_remaining = self.remaining_var.get().strip()
        target: float | None = None
        remaining: float | None = None
        try:
            if raw_target:
                target = parse_target_gpa(raw_target)
            if raw_remaining:
                remaining = parse_remaining_ects(raw_remaining)
        except InputError as exc:
            try:
                self._hint_label.configure(
                    text=self.app._localize(str(exc)),
                    fg=self.app.theme.danger_text,
                )
            except tk.TclError:
                pass
            return
        self.app.target_gpa_var.set(
            "" if target is None else f"{target:.2f}"
        )
        self.app.target_remaining_ects_var.set(
            "" if remaining is None else format_number(remaining)
        )
        self.app._refresh_cgpa_graph_window()

    def _on_canvas_configure(self, _event: object | None = None) -> None:
        if self._draw_job is not None:
            try:
                self.after_cancel(self._draw_job)
            except tk.TclError:
                pass
        try:
            self._draw_job = self.after_idle(self._run_draw_job)
        except tk.TclError:
            self._draw_job = None

    def _run_draw_job(self) -> None:
        self._draw_job = None
        self._draw()

    def _draw(self) -> None:
        canvas = self.canvas
        app = self.app
        theme = app.theme
        px = app.px
        localize = app._localize
        try:
            canvas.delete("all")
            width = canvas.winfo_width()
            height = canvas.winfo_height()
            if width <= 1:
                width = int(float(canvas.cget("width")))
            if height <= 1:
                height = int(float(canvas.cget("height")))
        except tk.TclError:
            return
        width = max(width, px(360))
        height = max(height, px(240))

        left = px(48)
        right = px(24)
        top = px(36)
        bottom = px(72)
        plot_left = left
        plot_right = width - right
        plot_top = top
        plot_bottom = height - bottom
        if plot_right <= plot_left or plot_bottom <= plot_top:
            return

        def y_for(value: float) -> float:
            clamped = max(0.0, min(4.0, value))
            return plot_bottom - (clamped / 4.0) * (plot_bottom - plot_top)

        # Y grid and labels: 0.00 to 4.00.
        for tick in (0.0, 1.0, 2.0, 3.0, 4.0):
            y = y_for(tick)
            canvas.create_line(
                plot_left,
                y,
                plot_right,
                y,
                fill=theme.border,
                width=1,
                tags=("grid",),
            )
            canvas.create_text(
                plot_left - px(8),
                y,
                text=f"{tick:.1f}",
                anchor="e",
                fill=theme.muted,
                font=(FONT, 8),
                tags=("axis_label",),
            )

        # Legend along the top of the chart.
        legend_y = px(15)
        accent = theme.accent_text
        canvas.create_line(
            plot_left,
            legend_y,
            plot_left + px(22),
            legend_y,
            fill=accent,
            width=max(2, px(2)),
            tags=("legend",),
        )
        canvas.create_text(
            plot_left + px(28),
            legend_y,
            text=localize("CGPA after every semester"),
            anchor="w",
            fill=theme.muted,
            font=(FONT, 8),
            tags=("legend",),
        )
        second_x = plot_left + px(200)
        if second_x + px(150) < plot_right:
            canvas.create_line(
                second_x,
                legend_y,
                second_x + px(22),
                legend_y,
                fill=accent,
                width=max(2, px(2)),
                dash=(2, 4),
                tags=("legend",),
            )
            canvas.create_text(
                second_x + px(28),
                legend_y,
                text=localize("Dotted line to your target"),
                anchor="w",
                fill=theme.muted,
                font=(FONT, 8),
                tags=("legend",),
            )

        history = cgpa_history(app.semesters)
        points = [point for point in history if point.cgpa is not None]

        raw_target = app.target_gpa_var.get().strip()
        target: float | None = None
        if raw_target:
            try:
                target = parse_target_gpa(raw_target)
            except InputError:
                target = None

        remaining_raw = app.target_remaining_ects_var.get().strip()
        remaining: float | None = None
        if remaining_raw:
            try:
                remaining = parse_remaining_ects(remaining_raw)
            except InputError:
                remaining = None

        y_target: float | None = None
        if target is not None:
            y_target = y_for(target)
            canvas.create_line(
                plot_left,
                y_target,
                plot_right,
                y_target,
                fill=theme.muted,
                width=1,
                dash=(2, 6),
                tags=("target_line",),
            )
            if y_target > plot_top + px(22):
                label_y = y_target - px(7)
                anchor = "se"
            else:
                label_y = y_target + px(7)
                anchor = "ne"
            canvas.create_text(
                plot_right - px(4),
                label_y,
                text=f"{localize('Target')} {target:.2f}",
                anchor=anchor,
                fill=accent,
                font=(FONT, 8, "bold"),
                tags=("target_label",),
            )

        plan = self._current_plan()
        projected_semesters = (
            project_target_semesters(plan) if plan is not None else []
        )
        self._last_draw = {
            "points": points,
            "target": target,
            "remaining": remaining,
            "plan": plan,
            "projected": projected_semesters,
        }

        if not points:
            canvas.create_text(
                (plot_left + plot_right) / 2.0,
                (plot_top + plot_bottom) / 2.0,
                text=localize(
                    "No graded semesters yet \u2014 add grades to see your CGPA."
                ),
                fill=theme.muted,
                font=(FONT, 10),
                justify="center",
                width=max(px(120), plot_right - plot_left - px(20)),
                tags=("empty_message",),
            )
            return

        has_projection = target is not None and y_target is not None
        if has_projection:
            projected_slots = max(1, len(projected_semesters))
        else:
            projected_slots = 0
        slots = len(points) + projected_slots
        rotate_labels = slots > 4
        usable_left = plot_left + px(18)
        usable_right = plot_right - px(18)
        if slots <= 1:
            xs = [(plot_left + plot_right) / 2.0]
        else:
            xs = [
                usable_left
                + index * (usable_right - usable_left) / (slots - 1)
                for index in range(slots)
            ]

        line_coords: list[float] = []
        for index, point in enumerate(points):
            assert point.cgpa is not None
            x = xs[index]
            y = y_for(point.cgpa)
            line_coords.extend((x, y))

        if len(points) > 1:
            canvas.create_line(
                *line_coords,
                fill=accent,
                width=max(2, px(2)),
                capstyle=tk.ROUND,
                joinstyle=tk.ROUND,
                tags=("actual_line",),
            )

        radius = max(3, px(4))
        for index, point in enumerate(points):
            assert point.cgpa is not None
            x = xs[index]
            y = y_for(point.cgpa)
            canvas.create_oval(
                x - radius,
                y - radius,
                x + radius,
                y + radius,
                fill=accent,
                outline=theme.card,
                width=max(1, px(1)),
                tags=("actual_point", f"semester_{index}"),
            )
            label_y = y - radius - px(4)
            anchor = "s"
            if label_y < plot_top + px(8):
                label_y = y + radius + px(4)
                anchor = "n"
            canvas.create_text(
                x,
                label_y,
                text=f"{point.cgpa:.2f}",
                anchor=anchor,
                fill=theme.ink,
                font=(FONT, 8, "bold"),
                tags=("actual_value", f"value_{index}"),
            )
            label = localize(point.semester)
            if len(label) > 16:
                label = label[:15] + "\u2026"
            if rotate_labels:
                canvas.create_text(
                    x + px(3),
                    plot_bottom + px(8),
                    text=label,
                    angle=30,
                    anchor="ne",
                    fill=theme.muted,
                    font=(FONT, 8),
                    tags=("semester_label",),
                )
            else:
                canvas.create_text(
                    x,
                    plot_bottom + px(10),
                    text=label,
                    anchor="n",
                    fill=theme.muted,
                    font=(FONT, 8),
                    tags=("semester_label",),
                )

        if has_projection:
            assert target is not None and y_target is not None
            last_index = len(points) - 1
            assert points[last_index].cgpa is not None
            prev_x = xs[last_index]
            prev_y = y_for(points[last_index].cgpa)
            diamond = max(4, px(5))
            if projected_semesters:
                for offset, projected in enumerate(projected_semesters):
                    x1 = xs[len(points) + offset]
                    y1 = y_for(projected.cgpa)
                    canvas.create_line(
                        prev_x,
                        prev_y,
                        x1,
                        y1,
                        fill=accent,
                        width=max(2, px(2)),
                        dash=(2, 5),
                        tags=("projection_line",),
                    )
                    canvas.create_polygon(
                        x1,
                        y1 - diamond,
                        x1 + diamond,
                        y1,
                        x1,
                        y1 + diamond,
                        x1 - diamond,
                        y1,
                        fill=theme.card,
                        outline=accent,
                        width=max(2, px(2)),
                        tags=("projection_point", f"projected_{offset}"),
                    )
                    is_final = offset == len(projected_semesters) - 1
                    if not is_final:
                        value_y = y1 - diamond - px(4)
                        value_anchor = "s"
                        if value_y < plot_top + px(8):
                            value_y = y1 + diamond + px(4)
                            value_anchor = "n"
                        canvas.create_text(
                            x1,
                            value_y,
                            text=f"{projected.cgpa:.2f}",
                            anchor=value_anchor,
                            fill=accent,
                            font=(FONT, 8, "bold"),
                            tags=(
                                "projection_value",
                                f"projected_value_{offset}",
                            ),
                        )
                    if rotate_labels:
                        canvas.create_text(
                            x1 + px(3),
                            plot_bottom + px(8),
                            text=(
                                f"{localize('Semester')} +{projected.number}"
                            ),
                            angle=30,
                            anchor="ne",
                            fill=accent,
                            font=(FONT, 8, "bold"),
                            tags=("projection_label",),
                        )
                    else:
                        canvas.create_text(
                            x1,
                            plot_bottom + px(10),
                            text=(
                                f"{localize('Semester')} +{projected.number}"
                                f"\n{format_number(projected.ects)} ECTS"
                            ),
                            anchor="n",
                            fill=accent,
                            font=(FONT, 8, "bold"),
                            tags=("projection_label",),
                        )
                    prev_x, prev_y = x1, y1
            else:
                x1 = xs[len(points)]
                y1 = y_target
                canvas.create_line(
                    prev_x,
                    prev_y,
                    x1,
                    y1,
                    fill=accent,
                    width=max(2, px(2)),
                    dash=(2, 5),
                    tags=("projection_line",),
                )
                canvas.create_polygon(
                    x1,
                    y1 - diamond,
                    x1 + diamond,
                    y1,
                    x1,
                    y1 + diamond,
                    x1 - diamond,
                    y1,
                    fill=theme.card,
                    outline=accent,
                    width=max(2, px(2)),
                    tags=("projection_point",),
                )
                proj_label = localize("Projected")
                if remaining is not None and remaining > 0:
                    proj_label += f"\n{format_number(remaining)} ECTS"
                if rotate_labels:
                    canvas.create_text(
                        x1 + px(3),
                        plot_bottom + px(8),
                        text=localize("Projected"),
                        angle=30,
                        anchor="ne",
                        fill=accent,
                        font=(FONT, 8, "bold"),
                        tags=("projection_label",),
                    )
                else:
                    canvas.create_text(
                        x1,
                        plot_bottom + px(10),
                        text=proj_label,
                        anchor="n",
                        fill=accent,
                        font=(FONT, 8, "bold"),
                        tags=("projection_label",),
                    )

    def _close(self) -> None:
        app = self.app
        if getattr(app, "_cgpa_graph_window", None) is self:
            app._cgpa_graph_window = None
        try:
            self.destroy()
        except tk.TclError:
            pass

    def destroy(self) -> None:
        if self._draw_job is not None:
            try:
                self.after_cancel(self._draw_job)
            except tk.TclError:
                pass
            self._draw_job = None
        super().destroy()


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
        # Asian Mode is the Mandarin joke mode; it starts off and is restored
        # from the session below. Tooltips and widgets are built in English
        # first, then retranslated if the saved session had it switched on.
        self._asian_mode = False
        self._i18n_widgets: list[tk.Misc] = []
        self._i18n_headings: list[tuple[ttk.Treeview, str, str]] = []
        self._assistant_window: tk.Toplevel | None = None
        self._cgpa_graph_window: CgpaGraphWindow | None = None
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
        # Tips already said automatically during this app session. Automatic
        # updates never repeat one; only a deliberate Mr. Papers click may
        # show/say a tip again.
        self._assistant_used_tip_keys: set[str] = set()
        # Interactions remaining before another automatic tip is allowed.
        # Zero means the next automatic update may show one.
        self._assistant_tip_countdown = 0
        self._assistant_voice_pending: str | None = None
        self._assistant_voice_job: str | None = None
        self._asian_mode_greeting_job: str | None = None
        self._assistant_close_job: str | None = None
        # Semester reward clip (clapping cat over the mascot) state.
        self._cat_reward_ready = False
        self._cat_reward_playing = False
        self._cat_reward_job: str | None = None
        self._cat_reward_frames: list[str] = []
        self._cat_reward_index = 0
        self._cat_reward_photo: tk.PhotoImage | None = None
        self._cat_reward_item: int | None = None
        self._cat_reward_idle_job: str | None = None
        self._cat_reward_done_semesters: list[Semester] = []
        # The launch chime plays once, when the main window is first mapped.
        self._startup_sound_played = False
        # v3.14: Mr. Papers starts hidden until the user clicks Show.
        self._assistant_enabled = False
        self._assistant_verdict_step = 0
        self._assistant_import_from_empty = False
        # Secret-spot pokes so far, and where the mascot was last drawn
        # (ox, oy, pixels per local unit) for hit tests.
        self._assistant_private_step = 0
        self._assistant_geometry: tuple[float, float, float] | None = None
        self._assistant_tip_english: AssistantTip = ASSISTANT_TIPS["greeting"]
        self._assistant_verdict_context: tuple[float, str, int] | None = None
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
        self._build_assistant_window()
        self._build_welcome()
        self._bind_events()
        self._register_i18n()
        self._apply_theme()

        self._restore_session(self._session_data)
        self._sync_semester_controls()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Configure>", self._on_main_window_configure, add="+")

        # Start with a clean state and the cursor in the first field.
        self._refresh()
        self._update_preview()
        self._update_action_buttons()
        self._apply_assistant_visibility()
        if (
            self._session_path
            and self._onboarded
            and self._assistant_enabled
        ):
            # Returning user with Mr. Papers shown: he welcomes them back on
            # every launch (voice queued until the launch chime finishes).
            self._update_assistant("welcome_back")
        if self._session_path and not self._onboarded:
            self._show_welcome()
        else:
            self.name_entry.focus_set()
        # Only user actions after startup may set off the GPA reward clip.
        self._cat_reward_ready = True

    def px(self, value: float) -> int:
        """Scale a 96-DPI pixel measurement for the current display."""
        return int(round(value * self.scale_factor))

    # -- Asian Mode localisation -------------------------------------------

    def _localize(self, text: str) -> str:
        """Return ``text`` in Mandarin when Asian Mode is on, else unchanged."""
        if not getattr(self, "_asian_mode", False):
            return text
        return localize_zh(text)

    def _set_text(self, widget: tk.Misc, english: str, **options: object) -> None:
        """Remember the English source text and show its current translation."""
        try:
            setattr(widget, "_i18n_en", english)
        except (AttributeError, tk.TclError):
            pass
        if widget not in self._i18n_widgets:
            self._i18n_widgets.append(widget)
        widget.configure(text=self._localize(english), **options)

    def _register_i18n(self) -> None:
        """Collect every static label/button text and table heading once."""
        # These labels hold live numeric scores that are updated directly;
        # translating them must never overwrite the current value.
        dynamic_values = {
            getattr(self, name, None)
            for name in (
                "gpa_value_label",
                "cgpa_value_label",
                "total_credits_label",
                "total_points_label",
                "welcome_preview_value_label",
            )
        }

        def walk(widget: tk.Misc) -> None:
            for child in widget.winfo_children():
                if child in dynamic_values:
                    walk(child)
                    continue
                cls = child.winfo_class()
                if cls in (
                    "Label",
                    "TLabel",
                    "Button",
                    "TButton",
                    "Radiobutton",
                    "TRadiobutton",
                    "Checkbutton",
                    "TCheckbutton",
                ):
                    try:
                        text = str(child.cget("text"))
                    except tk.TclError:
                        text = ""
                    if text and not hasattr(child, "_i18n_en"):
                        child._i18n_en = text  # type: ignore[attr-defined]
                        if child not in self._i18n_widgets:
                            self._i18n_widgets.append(child)
                elif cls == "Treeview":
                    try:
                        columns = child.cget("columns")
                    except tk.TclError:
                        columns = ()
                    if isinstance(columns, str):
                        columns = columns.split()
                    for column in columns:
                        heading = str(child.heading(column, "text"))
                        if heading:
                            self._i18n_headings.append((child, str(column), heading))
                walk(child)

        walk(self)

    def _retranslate_ui(self) -> None:
        """Repaint every registered widget in the current language."""
        for widget in list(self._i18n_widgets):
            english = getattr(widget, "_i18n_en", None)
            if english is None:
                continue
            try:
                widget.configure(text=self._localize(english))
            except tk.TclError:
                pass
        for tree, column, english in self._i18n_headings:
            try:
                tree.heading(column, text=self._localize(english))
            except tk.TclError:
                pass
        for tip in self._tooltips:
            tip.refresh_language()
        self._refresh_scale_table_language()
        self.title(
            f"{APP_NAME_ZH if self._asian_mode else APP_NAME} {APP_VERSION}"
        )
        if self._assistant_window is not None:
            try:
                self._assistant_window.title(self._assistant_window_title())
            except tk.TclError:
                pass
        if hasattr(self, "semester_combo"):
            self._sync_semester_controls()
        self._refresh_assistant_tip_language()
        self._refresh_cgpa_graph_window()

    def _refresh_scale_table_language(self) -> None:
        tree = getattr(self, "scale_tree", None)
        if tree is None:
            return
        for band in GRADE_OPTIONS:
            score_text = (
                "No score" if band is NA_GRADE_BAND else band.score_label
            )
            try:
                tree.item(
                    band.grade,
                    values=(
                        self._localize(score_text),
                        band.grade,
                        f"{band.coefficient:.1f}",
                        band.ects_grade,
                    ),
                )
            except tk.TclError:
                pass

    def _toggle_asian_mode(self) -> str:
        """Flip the Mandarin joke mode on or off and remember the choice."""
        self.set_asian_mode(not self._asian_mode)
        return "break"

    def set_asian_mode(self, enabled: bool, *, save: bool = True) -> None:
        """Turn Asian Mode (Mandarin joke mode) on or off."""
        enabled = bool(enabled)
        was = self._asian_mode
        self._asian_mode = enabled
        self._update_asian_mode_button()
        if was != enabled:
            # Cancel any queued/playing Mr. Papers clip first so the switch
            # ringtone never overlaps a tip clip.
            self._cancel_pending_assistant_voice_job()
            self._cancel_asian_mode_greeting_job()
            self._assistant_voice_pending = None
            self._stop_assistant_voice()
            self._retranslate_ui()
            if enabled and self._play_asian_mode_sound():
                # Let the ringtone finish before Mr. Papers greets in Asian
                # Mode, so the two clips never talk over each other.
                if self._assistant_enabled:
                    self._schedule_asian_mode_greeting(
                        asian_mode_sound_duration_ms()
                        + ASSISTANT_STARTUP_VOICE_GAP_MS
                    )
        if save:
            self._save_session()

    def _update_asian_mode_button(self) -> None:
        button = getattr(self, "asian_mode_button", None)
        if button is None:
            return
        self._set_text(button, "Asian Mode")
        tooltip = getattr(self, "_asian_mode_tooltip", None)
        if tooltip is not None:
            tooltip.set_english_text(
                "Asian Mode is on \u2014 click to switch back to English"
                if self._asian_mode
                else "Joke mode: Mr. Papers turns Chinese and accepts nothing below a 4.00 GPA"
            )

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
            "asian_mode": self._asian_mode,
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
        # Mr. Papers is hidden by default: sessions that never chose to show
        # him (including older ones without the key) start with him hidden.
        self._assistant_enabled = (
            assistant_enabled if isinstance(assistant_enabled, bool) else False
        )
        asian_mode = data.get("asian_mode")
        self._asian_mode = asian_mode if isinstance(asian_mode, bool) else False
        self._update_asian_mode_button()
        if self._asian_mode:
            self._retranslate_ui()
        self._apply_assistant_visibility()
        self._sync_semester_controls()

    def _on_close(self) -> None:
        self._closing = True
        self._cancel_assistant_close()
        self._cancel_pending_assistant_voice_job()
        self._cancel_asian_mode_greeting_job()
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
        self._refresh_cgpa_graph_window()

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
        window = getattr(self, "_assistant_window", None)
        if window is not None:
            try:
                window.withdraw()
            except tk.TclError:
                pass

    def deiconify(self) -> None:
        """Show the main window again, together with Mr. Papers if enabled."""
        super().deiconify()
        if getattr(self, "_assistant_enabled", False):
            self._show_assistant_window()

    def destroy(self) -> None:
        """Stop pending animations, hover hints and voice clips before tearing down Tk."""
        for key in list(getattr(self, "_anim_jobs", {})):
            self._cancel_animation(key)
        for tip in getattr(self, "_tooltips", []):
            try:
                tip._hide()
            except tk.TclError:
                pass
        focus_job = getattr(self, "_course_focus_job", None)
        if focus_job is not None:
            self._course_focus_job = None
            try:
                self.after_cancel(focus_job)
            except tk.TclError:
                pass
        self._cancel_assistant_close()
        self._cancel_asian_mode_greeting_job()
        self._cancel_cat_reward_idle()
        self._cancel_cat_reward_job()
        self._cat_reward_playing = False
        self._cat_reward_photo = None
        self._cat_reward_item = None
        self._cat_reward_frames = []
        self._stop_assistant_voice()
        graph_window = getattr(self, "_cgpa_graph_window", None)
        if graph_window is not None:
            self._cgpa_graph_window = None
            try:
                graph_window.destroy()
            except tk.TclError:
                pass
        window = getattr(self, "_assistant_window", None)
        if window is not None:
            try:
                window.destroy()
            except tk.TclError:
                pass
            self._assistant_window = None
        super().destroy()

    def _on_window_unmap(self, event: object | None = None) -> None:
        widget = getattr(event, "widget", None)
        if widget is not None and widget is not self:
            return
        try:
            if self.state() != "normal" or not self.winfo_viewable():
                self._finish_animations()
            if self.state() in ("withdrawn", "iconic"):
                window = getattr(self, "_assistant_window", None)
                if window is not None:
                    window.withdraw()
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

        # The welcome screen uses larger versions of the header theme switch
        # and the accent button so its first-run text is easy to read.
        style.configure(
            "WelcomeSeg.Toolbutton",
            background=theme.header_seg_bg,
            foreground=theme.header_seg_fg,
            font=(FONT, 10, "bold"),
            borderwidth=0,
            focusthickness=0,
            padding=(px(12), px(6)),
            anchor="center",
            relief="flat",
        )
        style.map(
            "WelcomeSeg.Toolbutton",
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
            "WelcomeStart.TButton",
            background=theme.accent,
            foreground="#FFFFFF",
            font=(FONT, 13, "bold"),
            borderwidth=0,
            focusthickness=0,
            padding=(px(18), px(10)),
        )
        style.map(
            "WelcomeStart.TButton",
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
        body.pack(fill="both", expand=True, padx=px(20), pady=(px(3), px(3)))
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
        self.header_frame = header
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

        # Hide/Show Mr. Papers sits next to the theme switch in the header;
        # the choice is remembered in the session.
        self.assistant_toggle_button = ttk.Button(
            controls_row,
            text="Hide Mr. Papers",
            style="HeaderAction.TButton",
            command=self._toggle_assistant,
            cursor="hand2",
        )
        self.assistant_toggle_button.pack(side="left", padx=(0, px(12)))
        self._assistant_toggle_tooltip = _Tooltip(
            self.assistant_toggle_button,
            self,
            "Hide Mr. Papers for a calmer calculator",
        )
        self._tooltips.append(self._assistant_toggle_tooltip)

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

        # The action buttons are packed from the bottom up before the course
        # table, so they always keep their height and stay visible even when
        # the window is short; the table takes what is left and scrolls its
        # rows. Mr. Papers now lives in his own window beside the app.
        actions = self._frame(inner, "card_plain")
        actions.pack(side="bottom", fill="x")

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
        self.cgpa_graph_button = ttk.Button(
            cumulative_top,
            text="CGPA graph",
            style="Result.TButton",
            command=self._open_cgpa_graph,
            cursor="hand2",
        )
        self.cgpa_graph_button.pack(side="right", padx=(0, px(8)))
        self._tooltips.append(
            _Tooltip(
                self.cgpa_graph_button,
                self,
                "Show your CGPA after every semester and the dotted line "
                "to your desired final CGPA",
            )
        )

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
        fields.pack(fill="x", pady=(0, 0))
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
        picks.pack(fill="x", pady=(px(4), 0))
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
        self.target_semester_panel.pack(fill="x", pady=(px(5), 0))
        semester_top = self._frame(self.target_semester_panel, "plan_panel")
        semester_top.pack(fill="x", padx=px(10), pady=(px(5), 0))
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
            fill="x", padx=px(10), pady=(px(1), px(5))
        )

        # CGPA plan: only shown once at least one other semester exists.
        self.target_cgpa_panel = self._track(
            tk.Frame(self.target_content, highlightthickness=1, bd=0),
            "plan_panel",
        )
        cgpa_top = self._frame(self.target_cgpa_panel, "plan_panel")
        cgpa_top.pack(fill="x", padx=px(10), pady=(px(4), 0))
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
            fill="x", padx=px(10), pady=(px(1), px(5))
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
        self.target_plan_hint_label.pack(fill="x", pady=(px(5), 0))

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
        band = self._frame(welcome, "header", height=px(86))
        band.pack(fill="x")
        band.pack_propagate(False)
        band_inner = self._frame(band, "header")
        band_inner.pack(fill="both", expand=True, padx=px(26))

        logo = self._track(
            tk.Canvas(
                band_inner,
                width=px(54),
                height=px(54),
                highlightthickness=0,
                bd=0,
            ),
            "header",
        )
        logo.pack(side="left", pady=px(16))
        self._draw_logo(logo, px(54))

        brand = self._frame(band_inner, "header")
        brand.pack(side="left", padx=(px(12), 0))
        self._label(
            brand, "on_header", APP_EYEBROW, (FONT, 9, "bold")
        ).pack(anchor="w")
        self._label(
            brand, "header_title", APP_NAME, (FONT, 20, "bold")
        ).pack(anchor="w")

        band_right = self._frame(band_inner, "header")
        band_right.pack(side="right")
        self._label(
            band_right, "on_header", APP_CREDIT, (FONT, 10, "bold")
        ).pack(side="left", padx=(0, px(20)))
        self._label(band_right, "on_header", "Theme", (FONT, 11)).pack(
            side="left", padx=(0, px(8))
        )
        self.welcome_theme_light_button = ttk.Radiobutton(
            band_right,
            text="Light",
            value=THEME_LIGHT,
            variable=self.theme_var,
            style="WelcomeSeg.Toolbutton",
            command=self._on_theme_changed,
            cursor="hand2",
        )
        self.welcome_theme_light_button.pack(side="left")
        self.welcome_theme_dark_button = ttk.Radiobutton(
            band_right,
            text="Dark",
            value=THEME_DARK,
            variable=self.theme_var,
            style="WelcomeSeg.Toolbutton",
            command=self._on_theme_changed,
            cursor="hand2",
        )
        self.welcome_theme_dark_button.pack(side="left", padx=(px(3), 0))

        content = self._frame(welcome, "window")
        content.pack(fill="both", expand=True, padx=px(46), pady=px(18))
        content.rowconfigure(0, weight=1)
        content.rowconfigure(1, weight=0)
        content.rowconfigure(2, weight=1)
        content.columnconfigure(0, weight=5, uniform="welcome")
        content.columnconfigure(1, weight=4, uniform="welcome")

        left = self._frame(content, "window")
        left.grid(row=1, column=0, sticky="nsew", padx=(0, px(34)))

        self._label(
            left, "window_accent", "WELCOME", (FONT, 11, "bold")
        ).pack(anchor="w")
        self._label(
            left,
            "window_title",
            "Start your first semester\nwith confidence.",
            (FONT, 30, "bold"),
            justify="left",
        ).pack(anchor="w", pady=(px(4), px(12)))
        self._label(
            left,
            "window_muted",
            "This calculator turns your predicted grades or scores into a "
            "semester GPA, and remembers every semester you add so your "
            "cumulative GPA is always up to date.",
            (FONT, 13),
            justify="left",
            wraplength=px(500),
        ).pack(anchor="w")

        steps = self._frame(left, "window")
        steps.pack(anchor="w", fill="x", pady=(px(20), 0))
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
            row.pack(fill="x", anchor="w", pady=(0, px(14)))
            self._label(
                row, "window_accent", number, (FONT, 16, "bold"), width=2, anchor="w"
            ).pack(side="left", anchor="n")
            text_col = self._frame(row, "window")
            text_col.pack(side="left", fill="x", expand=True)
            self._label(
                text_col, "window_title", heading, (FONT, 14, "bold")
            ).pack(anchor="w")
            self._label(
                text_col,
                "window_muted",
                body,
                (FONT, 12),
                justify="left",
                wraplength=px(500),
            ).pack(anchor="w", pady=(px(2), 0))

        self.welcome_notice_label = self._label(
            left,
            "window_danger",
            ECTS_NOTICE_TEXT,
            (FONT, 11, "bold"),
            anchor="w",
            justify="left",
            wraplength=px(510),
        )
        self.welcome_notice_label.pack(anchor="w", pady=(px(2), 0))

        self.welcome_start_button = ttk.Button(
            left,
            text=f"Start with my {self.semesters[0].name}",
            style="WelcomeStart.TButton",
            command=self._finish_welcome,
            cursor="hand2",
        )
        self.welcome_start_button.pack(anchor="w", pady=(px(12), px(8)))
        self._label(
            left,
            "window_muted",
            "Press Enter to begin  \u00b7  Everything is saved on this PC.",
            (FONT, 10),
        ).pack(anchor="w")

        # A non-interactive preview of the main interface ("starter" card).
        card = self._make_card(content)
        card.grid(row=1, column=1, sticky="new")
        inner = self._frame(card, "card_plain")
        inner.pack(fill="both", expand=True, padx=px(22), pady=px(20))

        preview_top = self._frame(inner, "card_plain")
        preview_top.pack(fill="x")
        self._label(
            preview_top,
            "badge",
            "STARTER PREVIEW",
            (FONT, 10, "bold"),
            padx=px(10),
            pady=px(5),
        ).pack(side="left")
        self._label(preview_top, "muted", "Illustrative data", (FONT, 10)).pack(
            side="right"
        )

        self._label(
            inner, "title", "Your semester at a glance", (FONT, 17, "bold")
        ).pack(anchor="w", pady=(px(12), 0))
        gpa_row = self._frame(inner, "card_plain")
        gpa_row.pack(fill="x", pady=(px(2), 0))
        self.welcome_preview_value_label = self._label(
            gpa_row, "title", f"{WELCOME_PREVIEW_GPA:.2f}", (FONT, 36, "bold")
        )
        self.welcome_preview_value_label.pack(side="left")
        self._label(gpa_row, "muted", "/ 4.00", (FONT, 13)).pack(
            side="left", anchor="s", padx=(px(8), 0), pady=(0, px(9))
        )
        self._label(
            inner,
            "accent_text",
            "CUMULATIVE GPA  \u00b7  3 SEMESTERS",
            (FONT, 10, "bold"),
        ).pack(anchor="w")

        divider = self._track(tk.Frame(inner, height=1, bd=0), "divider")
        divider.pack(fill="x", pady=(px(12), px(10)))

        table = self._frame(inner, "card_plain")
        table.pack(fill="x")
        table.columnconfigure(0, weight=1)
        for column, heading in enumerate(("SUBJECT", "GRADE", "ECTS", "PTS")):
            self._label(
                table, "muted", heading, (FONT, 10, "bold")
            ).grid(
                row=0,
                column=column,
                sticky="w" if column == 0 else "e",
                padx=(0, px(10)) if column < 3 else 0,
                pady=(0, px(5)),
            )
        sample_rows = (
            ("Calculus", "BA", "4", "14.00"),
            ("Physics", "AA", "3", "12.00"),
            ("Technical Writing", "BB", "2", "6.00"),
        )
        for row_index, row_values in enumerate(sample_rows, start=1):
            for column, value in enumerate(row_values):
                self._label(
                    table, "title", value, (FONT, 12)
                ).grid(
                    row=row_index,
                    column=column,
                    sticky="w" if column == 0 else "e",
                    padx=(0, px(10)) if column < 3 else 0,
                    pady=px(3),
                )

        divider2 = self._track(tk.Frame(inner, height=1, bd=0), "divider")
        divider2.pack(fill="x", pady=(px(10), px(8)))
        totals = self._frame(inner, "card_plain")
        totals.pack(fill="x")
        self._label(totals, "title", "TOTAL", (FONT, 12, "bold")).pack(side="left")
        self._label(
            totals, "title", "9 ECTS  \u00b7  32.00 pts", (FONT, 12, "bold")
        ).pack(side="right")

        divider3 = self._track(tk.Frame(inner, height=1, bd=0), "divider")
        divider3.pack(fill="x", pady=(px(12), px(10)))
        self._label(
            inner, "muted", "REMEMBERED SEMESTERS", (FONT, 10, "bold")
        ).pack(anchor="w", pady=(0, px(5)))
        remembered = (
            ("1st Semester", "3.83  \u00b7  30 ECTS"),
            ("2nd Semester", "3.95  \u00b7  30 ECTS"),
            ("3rd Semester", "3.56  \u00b7  in progress"),
        )
        for name, detail in remembered:
            row = self._frame(inner, "card_plain")
            row.pack(fill="x", pady=px(3))
            self._label(row, "title", name, (FONT, 12)).pack(side="left")
            self._label(row, "muted", detail, (FONT, 12)).pack(side="right")

        self._label(
            inner,
            "muted",
            "A preview of the main screen. Your own semesters start empty \u2014 "
            "you will add the first subject.",
            (FONT, 10),
            justify="left",
            wraplength=px(390),
        ).pack(anchor="w", pady=(px(14), 0))

    # -- separate assistant window -----------------------------------------

    def _assistant_window_title(self) -> str:
        if self._asian_mode:
            return f"{ASSISTANT_NAME_ZH} \u2014 绩点助手"
        return f"{ASSISTANT_NAME} \u2014 GPA Assistant"

    def _assistant_window_size(self) -> tuple[int, int]:
        return (
            self.px(ASSISTANT_WINDOW_WIDTH),
            self.px(ASSISTANT_CANVAS_HEIGHT + ASSISTANT_FOOTER_HEIGHT),
        )

    def _build_assistant_window(self) -> None:
        """Create Mr. Papers' own window (kept on the right of the app)."""
        self._assistant_bold_font = tkfont.Font(
            family=FONT, size=12, weight="bold"
        )
        self._assistant_regular_font = tkfont.Font(family=FONT, size=12)
        window = tk.Toplevel(self)
        window.withdraw()
        window.title(self._assistant_window_title())
        window.transient(self)
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", self._on_assistant_window_close)
        self._track(window, "window")
        self._assistant_window = window

        self.assistant_frame = self._frame(window, "card_plain")
        self.assistant_frame.pack(fill="both", expand=True)
        self.assistant_canvas = tk.Canvas(
            self.assistant_frame,
            width=self.px(ASSISTANT_WINDOW_WIDTH),
            height=self.px(ASSISTANT_CANVAS_HEIGHT),
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.assistant_canvas.pack(side="top", fill="both", expand=True)
        self._track(self.assistant_canvas, "card_plain")

        # Slim footer inside Mr. Papers' window: the Asian Mode switch lives
        # at its bottom-right, so it travels with him instead of the main
        # window.
        footer = self._frame(
            self.assistant_frame,
            "card_plain",
            height=self.px(ASSISTANT_FOOTER_HEIGHT),
        )
        footer.pack(side="bottom", fill="x")
        footer.pack_propagate(False)
        self.assistant_footer = footer
        self.asian_mode_button = ttk.Button(
            footer,
            text="Asian Mode",
            style="Secondary.TButton",
            command=self._toggle_asian_mode,
            cursor="hand2",
        )
        self.asian_mode_button.pack(
            side="right", anchor="e", padx=(0, self.px(10)), pady=(0, self.px(8))
        )
        self._asian_mode_tooltip = _Tooltip(
            self.asian_mode_button,
            self,
            "Joke mode: Mr. Papers turns Chinese and accepts nothing below a 4.00 GPA",
        )
        self._tooltips.append(self._asian_mode_tooltip)

        self._assistant_tip = ASSISTANT_TIPS["greeting"]
        self._assistant_tip_english = ASSISTANT_TIPS["greeting"]
        self.assistant_canvas.bind("<Configure>", self._on_assistant_configure)
        self.assistant_canvas.bind("<Button-1>", self._on_assistant_clicked)
        self._assistant_canvas_tooltip = _Tooltip(
            self.assistant_canvas,
            self,
            f"Click {ASSISTANT_NAME} for another tip",
        )
        self._tooltips.append(self._assistant_canvas_tooltip)
        try:
            win_w, win_h = self._assistant_window_size()
            window.geometry(f"{win_w}x{win_h}")
        except tk.TclError:
            pass

    def _position_assistant_window(self) -> None:
        """Place his window just to the right of the main window."""
        window = getattr(self, "_assistant_window", None)
        if window is None:
            return
        main_x: int | None = None
        main_y: int | None = None
        main_w = 0
        try:
            match = _GEOMETRY_RE.match(self.geometry().strip())
        except tk.TclError:
            match = None
        if match and int(match.group(1)) > 1:
            main_w = int(match.group(1))
            main_x, main_y = int(match.group(3)), int(match.group(4))
        else:
            try:
                main_w = self.winfo_width()
                main_x, main_y = self.winfo_rootx(), self.winfo_rooty()
            except tk.TclError:
                return
        if main_w <= 1:
            main_w = self.px(DEFAULT_WINDOW_WIDTH)
        if main_x is None or main_y is None:
            return
        win_w, win_h = self._assistant_window_size()
        margin = self.px(ASSISTANT_WINDOW_MARGIN)
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        x = main_x + main_w + self.px(ASSISTANT_WINDOW_GAP)
        if x + win_w > screen_w - margin:
            x = screen_w - win_w - margin
        x = max(margin, x)
        y = max(
            margin,
            min(main_y, max(margin, screen_h - win_h - self.px(40))),
        )
        try:
            window.geometry(f"{win_w}x{win_h}+{int(x)}+{int(y)}")
        except tk.TclError:
            pass

    def _show_assistant_window(self) -> None:
        """Show his window beside the app unless the app is hidden."""
        window = getattr(self, "_assistant_window", None)
        if window is None:
            return
        try:
            if self.state() == "withdrawn" or not self.winfo_ismapped():
                window.withdraw()
                return
            self._position_assistant_window()
            window.deiconify()
            window.lift()
            self._draw_assistant()
        except tk.TclError:
            pass

    def _on_assistant_window_close(self) -> None:
        """Closing his window with the X hides him, like the header button."""
        self.set_assistant_enabled(False)

    def _on_main_window_configure(self, event: object | None = None) -> None:
        """Follow the main window when it moves or resizes."""
        widget = getattr(event, "widget", None)
        if widget is not None and widget is not self:
            return
        if not self._assistant_enabled and not getattr(
            self, "_cat_reward_playing", False
        ):
            return
        window = getattr(self, "_assistant_window", None)
        if window is None:
            return
        try:
            if self.state() != "withdrawn" and window.state() != "withdrawn":
                self._position_assistant_window()
        except tk.TclError:
            pass

    def _show_welcome(self) -> None:
        self._set_text(
            self.welcome_start_button,
            f"Start with my {self.semesters[0].name}",
        )
        self.welcome_frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.welcome_frame.lift()
        footer = getattr(self, "footer_frame", None)
        if footer is not None:
            footer.lift()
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
        names = [self._localize(semester.name) for semester in self.semesters]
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
            self._localize("Rename semester"),
            self._localize("Semester name:"),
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
            self._localize("Delete semester"),
            self._localize(
                f"Delete \u201c{semester.name}\u201d{detail}?\n"
                "This cannot be undone."
            ),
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
            self._set_text(self.input_label, "Predicted grade")
        else:
            self.grade_combo.grid_remove()
            self.score_entry.grid()
            self._set_text(self.input_label, "Predicted score (0\u2013100)")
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
        self._set_text(self.feedback_label, text, fg=self._feedback_color())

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
        # Typing or changing a field means the user is still filling in
        # courses, so push the reward clip's quiet-pause timer back.
        self._schedule_gpa_reward_check()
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
        self._set_text(self.add_button, "Add subject")
        self.cancel_edit_button.pack_forget()
        self._set_text(self.add_title_label, "Add a subject")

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
        self._set_text(self.add_button, "Save changes")
        self._set_text(self.add_title_label, "Edit subject")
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
            self._localize("Clear all subjects"),
            self._localize(
                f"Remove all {count} {subject_word} from this semester?"
            ),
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
        """Turn Mr. Papers on or off, updating the layout and saved session.

        Showing him always starts with his greeting (and greeting clip), even
        if that same line was on screen before he was hidden.
        """
        was_enabled = self._assistant_enabled
        self._assistant_enabled = bool(enabled)
        if self._assistant_enabled and not was_enabled:
            self._assistant_spoken_key = None
            self._cancel_pending_assistant_voice_job()
            self._cancel_asian_mode_greeting_job()
            self._assistant_voice_pending = None
            self._assistant_tip_countdown = 0
            self._apply_assistant_visibility()
            self._assistant_override = "greeting"
            self._set_assistant_tip(ASSISTANT_TIPS["greeting"])
        else:
            self._apply_assistant_visibility()
            if self._assistant_enabled:
                self._update_assistant()
        if save:
            self._save_session()

    def _apply_assistant_visibility(self) -> None:
        """Show or hide Mr. Papers' window and keep the header toggle in sync."""
        enabled = self._assistant_enabled
        if hasattr(self, "assistant_toggle_button"):
            self._set_text(
                self.assistant_toggle_button,
                "Hide Mr. Papers" if enabled else "Show Mr. Papers",
            )
        if hasattr(self, "_assistant_toggle_tooltip"):
            self._assistant_toggle_tooltip.set_english_text(
                "Hide Mr. Papers for a calmer calculator"
                if enabled
                else "Bring Mr. Papers back for tips and roasts"
            )
        window = getattr(self, "_assistant_window", None)
        if enabled:
            self._show_assistant_window()
            self._draw_assistant()
        else:
            had_audio = (
                self._assistant_voice_pending is not None
                or self._assistant_spoken_key is not None
            )
            self._cancel_pending_assistant_voice_job()
            self._cancel_asian_mode_greeting_job()
            self._assistant_voice_pending = None
            if had_audio:
                self._stop_assistant_voice()
            if window is not None:
                try:
                    window.withdraw()
                except tk.TclError:
                    pass

    def _on_assistant_configure(self, _event: object | None = None) -> None:
        self._draw_assistant()

    def _on_assistant_clicked(self, event: object | None = None) -> str:
        """Clicking the mascot or bubble shows the next general tip.

        One small hidden spot on the mascot is different: poking him there
        starts the stop / warnings sequence. ``event`` may be None (or carry
        no coordinates), in which case the click counts as a normal one.
        """
        if getattr(self, "_cat_reward_playing", False):
            # The stick-man is off screen for the reward clip, so there is
            # nobody to poke and no tip to advance until it finishes.
            return "break"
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
            self._set_assistant_tip(tip)
            self._assistant_override = self._assistant_tip.key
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

    def _cancel_assistant_close(self) -> None:
        """Cancel a pending close-after-OUCH countdown, if any."""
        job = getattr(self, "_assistant_close_job", None)
        if job is None:
            return
        self._assistant_close_job = None
        try:
            self.after_cancel(job)
        except (tk.TclError, ValueError):
            pass

    def _close_after_private_spot(self) -> None:
        """Finish the hidden-spot sequence after the last warning clip."""
        self._assistant_close_job = None
        if not self._closing:
            self._on_close()

    def _on_assistant_private_click(self) -> str:
        """One poke on the hidden spot: OUCH, then dare them to do it again.

        Each poke steps through ``ASSISTANT_PRIVATE_KEYS``. After the final
        warning the app closes once its clip finishes; one more poke while
        that countdown is running closes it immediately.
        """
        if self._assistant_close_job is not None:
            self._cancel_assistant_close()
            self._on_close()
            return "break"
        step = self._assistant_private_step % len(ASSISTANT_PRIVATE_KEYS)
        key = ASSISTANT_PRIVATE_KEYS[step]
        self._assistant_private_step += 1
        self._assistant_override = key
        self._set_assistant_tip(ASSISTANT_TIPS[key])
        if step == len(ASSISTANT_PRIVATE_KEYS) - 1:
            delay = (
                assistant_voice_duration_ms(key, asian=self._asian_mode)
                + ASSISTANT_CLOSE_GRACE_MS
            )
            self._assistant_close_job = self.after(
                delay, self._close_after_private_spot
            )
        return "break"

    def _contextual_assistant_tip(
        self, *, allow_verdict: bool = True
    ) -> AssistantTip | None:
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
        # The opening greeting is reserved for the start of a session; an
        # empty calculator later on stays silent instead of saying it again.
        if not self.courses:
            return None
        if on_target_tab:
            return ASSISTANT_TIPS["target_tab"]
        if allow_verdict:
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
        step = self._assistant_verdict_step
        key, pose, text = assistant_verdict(value, metric, step)
        self._assistant_verdict_step += 1
        label = "CGPA" if metric == "CGPA" else "GPA"
        return AssistantTip(
            key, pose, text, metric=label, value=value, verdict_step=step
        )

    def _assistant_tip_is_used(self, tip: AssistantTip) -> bool:
        """True when this tip was already said in the current app session."""
        used = self._assistant_used_tip_keys
        return tip.key in used or self._localized_tip(tip).key in used

    def _assistant_auto_tip_due(self, event_key: str | None) -> bool:
        """Pace automatic tips while letting errors and milestones react."""
        if not self._assistant_enabled:
            # Hidden updates keep the stored bubble state without consuming
            # (or being blocked by) the visible tip pacing.
            return True
        if event_key in ASSISTANT_IMMEDIATE_TIP_EVENTS:
            self._assistant_tip_countdown = ASSISTANT_TIP_INTERVAL - 1
            return True
        if self._assistant_tip_countdown > 0:
            self._assistant_tip_countdown -= 1
            return False
        self._assistant_tip_countdown = ASSISTANT_TIP_INTERVAL - 1
        return True

    def _update_assistant(self, event_key: str | None = None) -> None:
        """Show a fresh reaction or contextual tip when it is due.

        Tips are shown at most once per app session, only every few
        interactions, and only for the event or on-screen state that asked
        for them. There is no fallback carousel of unrelated tips, and the
        opening greeting never returns here. Deliberate clicks on Mr. Papers
        may still replay any tour tip.
        """
        if not hasattr(self, "assistant_canvas"):
            return
        if event_key == "verdict":
            self._assistant_override = "verdict"
            verdict = self._assistant_verdict_tip()
            tip = verdict if verdict is not None else ASSISTANT_TIPS["verdict_empty"]
            self._set_assistant_tip(tip)
            self._assistant_override = self._assistant_tip.key
            return
        if not self._assistant_auto_tip_due(event_key):
            return
        if event_key is None:
            tip = self._contextual_assistant_tip()
            if tip is None or self._assistant_tip_is_used(tip):
                return
            self._assistant_override = None
            self._set_assistant_tip(tip)
            return
        preferred = ASSISTANT_TIPS[event_key]
        if self._assistant_tip_is_used(preferred):
            return
        self._assistant_override = preferred.key
        self._set_assistant_tip(preferred)

    def _localized_tip(self, tip: AssistantTip) -> AssistantTip:
        """Return the tip as Mr. Papers shows it in the active language."""
        if not self._asian_mode:
            return tip
        if tip.key.startswith("verdict_") and tip.metric is not None:
            metric = tip.metric
            value = tip.value if tip.value is not None else 0.0
            step = tip.verdict_step
            key, pose, text = assistant_verdict_zh(value, metric, step)
            return AssistantTip(
                key, pose, text, metric=metric, value=value, verdict_step=step
            )
        text = ASSISTANT_TIPS_ZH.get(tip.key)
        if text is None:
            text = localize_zh(tip.text)
        return AssistantTip(tip.key, tip.pose, text)

    def _refresh_assistant_tip_language(self) -> None:
        """Repaint the current tip in the active language without speaking."""
        english = getattr(self, "_assistant_tip_english", self._assistant_tip)
        self._assistant_tip = self._localized_tip(english)
        if self._assistant_enabled:
            self._assistant_used_tip_keys.add(self._assistant_tip.key)
        if self._assistant_enabled or getattr(self, "_cat_reward_playing", False):
            self._draw_assistant()

    def _set_assistant_tip(self, tip: AssistantTip) -> None:
        # Compare with the last tip the assistant spoke, not just the one on
        # screen, so the very first greeting gets its clip too while a
        # repaint or a repeat of the same tip stays silent.
        self._cancel_asian_mode_greeting_job()
        self._assistant_tip_english = tip
        display = self._localized_tip(tip)
        changed = display.key != self._assistant_spoken_key
        self._assistant_tip = display
        if not self._assistant_enabled:
            return
        self._assistant_used_tip_keys.update((tip.key, display.key))
        self._draw_assistant()
        if not changed:
            return
        self._assistant_spoken_key = display.key
        self._cancel_pending_assistant_voice_job()
        self._assistant_voice_pending = None
        self._play_assistant_voice(display.key)

    def _play_assistant_voice(self, key: str) -> None:
        """Play the voice clip for ``key`` (Windows, WAV only).

        The app bundles English clips in ``assets/voice`` and the heavy-accent
        Asian Mode clips in ``assets/voice_asian``; drop in your own WAV with
        the same name to replace one. Missing clips stay silent. Sessions
        without a session path (tests and scripts) stay silent, and other
        platforms simply skip playback.
        """
        if (
            sys.platform != "win32"
            or not self._session_path
            or not self._assistant_enabled
            or getattr(self, "_cat_reward_playing", False)
        ):
            return
        path = assistant_voice_path(key, asian=self._asian_mode)
        if not os.path.exists(path):
            return
        self._cancel_pending_assistant_voice_job()
        if not self._startup_sound_played or not self._animations_enabled():
            # The window may not be mapped yet (first launch): remember the
            # clip and play it from _on_window_mapped once it is visible and
            # after the launch chime has finished.
            self._assistant_voice_pending = key
            return
        self._assistant_voice_pending = None
        self._stop_assistant_voice()
        self._play_sound_file(path)

    def _play_sound_file(self, path: str) -> None:
        """Start an asynchronous WAV clip on Windows (no-op elsewhere)."""
        # While the cat reward clip is on screen only its own soundtrack may
        # play; regular app clips are suppressed until it finishes.
        if getattr(self, "_cat_reward_playing", False):
            return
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

    def _play_cat_reward_sound(self) -> None:
        """Play the reward clip's own soundtrack (Windows only)."""
        if sys.platform != "win32" or not self._session_path:
            return
        path = cat_reward_sound_path()
        if not os.path.exists(path):
            return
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

    def _play_asian_mode_sound(self) -> bool:
        """Play the switch ringtone, replacing any clip already playing.

        Returns True only when the ringtone actually started, so callers can
        wait for it to finish before speaking.
        """
        if (
            sys.platform != "win32"
            or not self._session_path
            or not self._animations_enabled()
            or getattr(self, "_cat_reward_playing", False)
        ):
            return False
        path = asian_mode_sound_path()
        if not os.path.exists(path):
            return False
        self._stop_assistant_voice()
        self._play_sound_file(path)
        return True

    def _cancel_asian_mode_greeting_job(self) -> None:
        job = getattr(self, "_asian_mode_greeting_job", None)
        if job is None:
            return
        self._asian_mode_greeting_job = None
        try:
            self.after_cancel(job)
        except (tk.TclError, ValueError):
            pass

    def _schedule_asian_mode_greeting(self, delay_ms: int) -> None:
        """Greet in Mandarin once the switch ringtone has finished."""
        self._cancel_asian_mode_greeting_job()
        try:
            self._asian_mode_greeting_job = self.after(
                max(0, delay_ms), self._greet_in_asian_mode
            )
        except tk.TclError:
            self._asian_mode_greeting_job = None

    def _greet_in_asian_mode(self) -> None:
        self._asian_mode_greeting_job = None
        if (
            self._closing
            or not self._asian_mode
            or not self._assistant_enabled
            or getattr(self, "_cat_reward_playing", False)
        ):
            return
        self._assistant_override = "greeting"
        # The switch greeting is a deliberate reaction to changing language,
        # so play it even if that same tip was already heard in English.
        self._assistant_spoken_key = None
        self._set_assistant_tip(ASSISTANT_TIPS["greeting"])

    def _stop_assistant_voice(self) -> None:
        if sys.platform != "win32":
            return
        try:
            import winsound

            winsound.PlaySound(None, winsound.SND_PURGE)
        except (ImportError, RuntimeError):
            pass

    def _play_startup_sound(self) -> bool:
        """Play the launch chime once; return True only if it started now."""
        if self._startup_sound_played:
            return False
        if (
            sys.platform != "win32"
            or not self._session_path
            or not self._animations_enabled()
        ):
            return False
        path = startup_sound_path()
        if not os.path.exists(path):
            # No chime to wait for: let Mr. Papers greet at once.
            self._startup_sound_played = True
            return False
        self._startup_sound_played = True
        self._play_sound_file(path)
        return True

    def _cancel_pending_assistant_voice_job(self) -> None:
        if self._assistant_voice_job is None:
            return
        try:
            self.after_cancel(self._assistant_voice_job)
        except tk.TclError:
            pass
        self._assistant_voice_job = None

    def _schedule_pending_assistant_voice(self, key: str) -> None:
        """Queue the greeting so it starts right after the launch chime."""
        self._cancel_pending_assistant_voice_job()
        delay = startup_sound_duration_ms() + ASSISTANT_STARTUP_VOICE_GAP_MS
        self._assistant_voice_job = self.after(
            max(0, delay),
            lambda pending=key: self._play_deferred_assistant_voice(pending),
        )

    def _play_deferred_assistant_voice(self, key: str) -> None:
        self._assistant_voice_job = None
        if (
            self._closing
            or not self._assistant_enabled
            or self._assistant_voice_pending != key
        ):
            return
        self._play_assistant_voice(key)

    def _on_window_mapped(self, event: object | None = None) -> None:
        """Play the launch chime and any clip requested before it was visible."""
        widget = getattr(event, "widget", None)
        if widget is not None and widget is not self:
            return
        if self._assistant_enabled:
            self._show_assistant_window()
        startup_played = self._play_startup_sound()
        if self._assistant_voice_pending and self._assistant_enabled:
            key = self._assistant_voice_pending
            if self._assistant_voice_job is not None:
                # Already queued behind the chime; a second Map event keeps it.
                return
            if startup_played:
                # Let the chime finish before Mr. Papers says hello.
                self._schedule_pending_assistant_voice(key)
            else:
                self._assistant_voice_pending = None
                self._play_assistant_voice(key)
        else:
            self._cancel_pending_assistant_voice_job()
            self._assistant_voice_pending = None

    def _assistant_tokens(self, text: str) -> list[tuple[str, bool]]:
        """Split a tip into drawable tokens; Chinese breaks per character."""
        cjk = any("\u4e00" <= ch <= "\u9fff" for ch in text)
        if not cjk:
            return [
                (word, index == 0 and word == ASSISTANT_TIP_PREFIX)
                for index, word in enumerate(text.split())
            ]
        tokens: list[tuple[str, bool]] = []
        rest = text.strip()
        if rest.startswith(ASSISTANT_TIP_PREFIX_ZH):
            tokens.append((ASSISTANT_TIP_PREFIX_ZH, True))
            rest = rest[len(ASSISTANT_TIP_PREFIX_ZH):]
        for piece in re.findall(r"[A-Za-z0-9][A-Za-z0-9.%+\-/]*|.", rest):
            if piece.isspace():
                continue
            tokens.append((piece, False))
        return tokens

    def _assistant_space_join(self, text: str) -> bool:
        return not any("\u4e00" <= ch <= "\u9fff" for ch in text)

    def _wrap_assistant_text(
        self, text: str, max_width: int
    ) -> list[list[tuple[str, bool]]]:
        """Split ``text`` into lines of (word, is_bold) that fit ``max_width``."""
        tokens = self._assistant_tokens(text)
        if not tokens:
            return [[("", False)]]
        bold = self._assistant_bold_font
        regular = self._assistant_regular_font
        space = regular.measure(" ") if self._assistant_space_join(text) else 0
        lines: list[list[tuple[str, bool]]] = []
        current: list[tuple[str, bool]] = []
        width = 0
        for word, is_bold in tokens:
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
        """Repaint the stick-man mascot with his speech bubble above him."""
        if not hasattr(self, "assistant_canvas"):
            return
        if not self._assistant_enabled and not getattr(
            self, "_cat_reward_playing", False
        ):
            return
        canvas = self.assistant_canvas
        try:
            canvas.delete("all")
        except tk.TclError:
            return
        self._cat_reward_item = None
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
            width = px(ASSISTANT_WINDOW_WIDTH)
        if height <= 1:
            height = px(ASSISTANT_CANVAS_HEIGHT)

        # Speech bubble at the top, spanning almost the whole window.
        pad_x = float(px(12))
        pad_y = float(px(8))
        margin = float(px(6))
        x1 = margin
        x2 = max(x1 + float(px(120)), float(width) - margin)
        lines = self._wrap_assistant_text(tip.text, int(x2 - x1 - 2 * pad_x))
        bold_font = self._assistant_bold_font
        regular_font = self._assistant_regular_font
        line_h = regular_font.metrics("linespace") + px(2)
        bubble_h = 2 * pad_y + len(lines) * line_h
        y1 = margin
        y2 = y1 + bubble_h
        outline = float(max(2, px(3)))
        tail = float(px(14))
        tail_half = float(px(9))

        canvas.create_polygon(
            *rounded_rect_points(x1, y1, x2, y2, float(px(15))),
            smooth=True,
            splinesteps=12,
            fill=bubble_fill,
            outline=line,
            width=outline,
            tags=("assistant-bubble",),
        )

        # Mascot below the bubble, bigger and centred in the remaining space.
        top_gap = float(px(8))
        bottom_margin = float(px(5))
        available_top = y2 + tail + top_gap
        available = float(height) - bottom_margin - available_top
        mascot_h = min(
            float(px(ASSISTANT_MASCOT_HEIGHT)),
            max(float(px(70)), available),
        )
        k = mascot_h / 240.0
        # Keep the body (local x=100) centred so the hidden spot never moves
        # when his pose changes between clicks.
        ox = (float(width) - 200.0 * k) / 2.0
        oy = float(height) - bottom_margin - mascot_h
        if available < float(px(70)):
            oy = available_top
        self._assistant_geometry = (ox, oy, k)

        # The reward clip replaces the stick-man for a few seconds: he is
        # left out completely so only the cat stands there, then he comes
        # back as soon as the clip finishes.
        if not getattr(self, "_cat_reward_playing", False):
            self._draw_stickman(
                canvas, ox, oy, k, tip.pose, line, gold, theme.card, self._asian_mode
            )

        # Tail pointing down from the bubble towards the mascot's head.
        tail_x = ox + 100.0 * k
        canvas.create_polygon(
            tail_x - tail_half,
            y2 - outline * 0.5,
            tail_x,
            y2 + tail,
            tail_x + tail_half,
            y2 - outline * 0.5,
            fill=bubble_fill,
            outline=line,
            width=outline,
            joinstyle=tk.ROUND,
            tags=("assistant-tail",),
        )
        canvas.create_rectangle(
            tail_x - tail_half + 2,
            y2 - outline,
            tail_x + tail_half - 2,
            y2 + outline,
            fill=bubble_fill,
            outline=bubble_fill,
            tags=("assistant-tail",),
        )

        # Words are drawn one by one so "Tip:" / "提示：" can be bold in the
        # accent colour while the rest uses the body ink colour.
        space = (
            regular_font.measure(" ") if self._assistant_space_join(tip.text) else 0
        )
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

        # Semester reward: the pre-rendered cat clip takes the character's
        # place, right where he would have been drawn.
        if getattr(self, "_cat_reward_playing", False):
            self._paint_cat_reward_frame()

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
        asian: bool = False,
    ) -> None:
        """Draw the approved stick-man mascot in local 210 x 240 units.

        ``k`` is pixels per local unit. The arms, legs, mortarboard and props
        follow ``design/stickman_concept.png`` (wave, tip, thumbs, think);
        the ``smug`` pose (raised brow, smirk and a little flame) is used for
        GPA roasts, and the ``cross`` pose (arms folded, frowning) is only
        used for the stop / warning reactions on his hidden spot. In Asian
        Mode he wears a big triangular conical hat and a long drooping
        mustache and goatee, all drawn with the same theme colours so both
        palettes stay readable.
        """
        if pose not in (
            ASSISTANT_POSE_WAVE,
            ASSISTANT_POSE_TIP,
            ASSISTANT_POSE_THUMBS,
            ASSISTANT_POSE_THINK,
            ASSISTANT_POSE_SMUG,
            ASSISTANT_POSE_CROSS,
        ):
            pose = ASSISTANT_POSE_WAVE
        tags = ("assistant-mascot",)
        if asian:
            tags = tags + ("assistant-asian",)

        def p(x: float, y: float) -> tuple[float, float]:
            return (ox + x * k, oy + y * k)

        def stroke(units: float) -> int:
            return max(2, int(round(units * k)))

        def path(
            points: Iterable[tuple[float, float]],
            units: float,
            color: str | None = None,
            extra_tags: tuple[str, ...] = (),
            smooth: bool = False,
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
                smooth=smooth,
                tags=tags + extra_tags,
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
        elif pose == ASSISTANT_POSE_SMUG:
            # One hand on the hip, the other raised with a little flame.
            path([(95, 110), (72, 128), (86, 146)], limb)
            path([(105, 110), (136, 116), (154, 96)], limb)
            path([(154, 96), (160, 86)], 6.2)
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

        # Headwear: in Asian Mode he wears a big triangular conical straw hat
        # (like the ones locals wear); otherwise his mortarboard cap with a
        # tassel (matches the app icon).
        if asian:
            hat_tags = tags + ("assistant-asian-hat",)
            # A big wide conical hat in the style of a traditional Asian
            # local's hat: apex high, brim as wide as he is, softly curved
            # underside.
            hat: list[float] = []
            for x, y in (
                (100, 0), (196, 38), (176, 44), (146, 48),
                (100, 50), (54, 48), (24, 44), (4, 38),
            ):
                px_x, px_y = p(x, y)
                hat.extend((px_x, px_y))
            canvas.create_polygon(
                *hat,
                fill=gold,
                outline=line,
                width=stroke(6.2),
                joinstyle=tk.ROUND,
                tags=hat_tags,
            )
            # Woven band along the brim.
            path([(16, 36), (54, 43), (100, 45), (146, 43), (184, 36)],
                 2.6, line, hat_tags, smooth=True)
        else:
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
        elif pose == ASSISTANT_POSE_SMUG:
            # One raised eyebrow and a sideways smirk.
            path([(105, 53), (118, 49)], 4.5)
            arc(88, 70, 118, 94, 20, 135, 5.5)
        elif asian:
            # Friendly smile just under his round glasses; the mustache and
            # long beard below frame it.
            arc(87, 72, 113, 90, 20, 160, 5.2)
        else:
            arc(84, 64, 116, 88, 25, 155, 5.5)

        if asian:
            beard_tags = tags + ("assistant-asian-beard",)
            # Long pointed goatee/beard flowing down over his chest, plus a
            # thin drooping Fu Manchu mustache, like the classic reference.
            beard: list[float] = []
            for x, y in (
                (91, 85), (100, 90), (109, 85),
                (109, 101), (106, 117), (103, 135), (100, 155),
                (97, 135), (94, 117), (91, 101),
            ):
                px_x, px_y = p(x, y)
                beard.extend((px_x, px_y))
            canvas.create_polygon(
                *beard,
                smooth=True,
                splinesteps=12,
                fill=line,
                outline=line,
                width=stroke(2.4),
                tags=beard_tags,
            )
            # Gold strands keep the long beard readable against his body.
            path([(100, 97), (100, 143)], 2.0, gold, beard_tags)
            path([(95, 98), (97, 120), (100, 143)], 1.5, gold, beard_tags)
            path([(105, 98), (103, 120), (100, 143)], 1.5, gold, beard_tags)
            # Mustache: two curved strands arching out and drooping well
            # below his chin on both sides.
            for side in (-1, 1):
                path(
                    [
                        (100, 77),
                        (100 + side * 6, 71),
                        (100 + side * 13, 72),
                        (100 + side * 16, 80),
                        (100 + side * 15, 94),
                    ],
                    5.0,
                    line,
                    beard_tags,
                    smooth=True,
                )
                path(
                    [
                        (100 + side * 15, 94),
                        (100 + side * 13, 107),
                        (100 + side * 9, 118),
                    ],
                    3.4,
                    line,
                    beard_tags,
                    smooth=True,
                )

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
        elif pose == ASSISTANT_POSE_SMUG:
            # A little gold flame floating above his raised hand.
            flame_units = [
                (166, 52),
                (158, 65),
                (160, 74),
                (165, 80),
                (168, 86),
                (174, 80),
                (179, 71),
                (176, 65),
                (170, 61),
            ]
            flame: list[float] = []
            for x, y in flame_units:
                px_x, px_y = p(x, y)
                flame.extend((px_x, px_y))
            canvas.create_polygon(
                *flame,
                smooth=True,
                splinesteps=12,
                fill=gold,
                outline=line,
                width=stroke(3.2),
                tags=tags,
            )
            inner = p(167, 75)
            canvas.create_oval(
                inner[0] - 3.0 * k,
                inner[1] - 4.0 * k,
                inner[0] + 3.0 * k,
                inner[1] + 2.0 * k,
                fill=gold,
                outline=gold,
                tags=tags,
            )

        # Asian Mode styling: a small gold lantern hanging beside him under
        # the big conical hat (lighthearted, not a caricature). The hat,
        # mustache and long beard are drawn at the head above.
        if asian:
            path([(42, 45), (42, 55)], 2.4, line)
            lantern = p(42, 66)
            canvas.create_oval(
                lantern[0] - 9.0 * k, lantern[1] - 11.0 * k,
                lantern[0] + 9.0 * k, lantern[1] + 11.0 * k,
                fill=gold, outline=line, width=stroke(2.6), tags=tags,
            )
            path([(42, 77), (42, 94)], 2.6, line)
            path([(39, 94), (42, 101), (45, 94)], 2.2, gold)
            path([(36, 50), (36, 56)], 2.0, line)
            path([(48, 50), (48, 56)], 2.0, line)

    # -- semester GPA reward clip -------------------------------------------

    def _active_semester_gpa(self) -> float | None:
        """GPA of the semester currently on screen, or None when ungraded."""
        if not self.courses:
            return None
        if sum(course.credits for course in self.courses) <= 0:
            return None
        try:
            return calculate_gpa(self.courses).gpa
        except ValueError:
            return None

    def _cat_reward_eligible(self) -> bool:
        """The cat reward needs enough subjects and a GPA above 3.5."""
        if len(self.courses) < CAT_REWARD_MIN_COURSES:
            return False
        gpa = self._active_semester_gpa()
        return gpa is not None and gpa > CAT_REWARD_GPA_THRESHOLD

    def _cancel_cat_reward_idle(self) -> None:
        job = getattr(self, "_cat_reward_idle_job", None)
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self._cat_reward_idle_job = None

    def _cat_reward_semester_done(self, semester: Semester) -> bool:
        return any(
            done is semester
            for done in getattr(self, "_cat_reward_done_semesters", [])
        )

    def _mark_cat_reward_semester(self, semester: Semester) -> None:
        if not self._cat_reward_semester_done(semester):
            self._cat_reward_done_semesters.append(semester)

    def _forget_cat_reward_semester(self, semester: Semester) -> None:
        self._cat_reward_done_semesters = [
            done
            for done in getattr(self, "_cat_reward_done_semesters", [])
            if done is not semester
        ]

    def _course_form_in_progress(self) -> bool:
        """True while the user is still editing a subject in the entry form."""
        if self._editing_index is not None:
            return True
        for name in ("name_var", "grade_var", "score_var", "credits_var"):
            var = getattr(self, name, None)
            if var is None:
                continue
            try:
                if var.get().strip():
                    return True
            except tk.TclError:
                return False
        return False

    def _schedule_gpa_reward_check(self) -> None:
        """Start a quiet-pause timer; the reward plays only if it runs out."""
        self._cancel_cat_reward_idle()
        if not getattr(self, "_cat_reward_ready", False) or self._closing:
            return
        if self._cat_reward_playing or not self._animations_enabled():
            return
        semester = self._active_semester
        gpa = self._active_semester_gpa()
        if gpa is None or gpa <= CAT_REWARD_GPA_THRESHOLD:
            # Dropping to 3.5 or below re-arms the reward for this semester.
            self._forget_cat_reward_semester(semester)
            return
        if not self._cat_reward_eligible():
            return
        if self._cat_reward_semester_done(semester):
            return
        if self._course_form_in_progress():
            return
        try:
            self._cat_reward_idle_job = self.after(
                CAT_REWARD_IDLE_MS, self._on_cat_reward_idle
            )
        except tk.TclError:
            self._cat_reward_idle_job = None

    def _on_cat_reward_idle(self) -> None:
        self._cat_reward_idle_job = None
        self._maybe_play_gpa_reward()

    def _maybe_play_gpa_reward(self) -> None:
        """Play the cat clip once, after the semester's GPA has settled > 3.5."""
        self._cancel_cat_reward_idle()
        if not getattr(self, "_cat_reward_ready", False) or self._closing:
            return
        if self._cat_reward_playing or not self._animations_enabled():
            return
        semester = self._active_semester
        gpa = self._active_semester_gpa()
        if gpa is None or gpa <= CAT_REWARD_GPA_THRESHOLD:
            self._forget_cat_reward_semester(semester)
            return
        if not self._cat_reward_eligible():
            return
        if self._cat_reward_semester_done(semester):
            return
        if self._course_form_in_progress():
            return
        self._start_cat_reward_clip()
        if self._cat_reward_playing:
            self._mark_cat_reward_semester(semester)

    def _start_cat_reward_clip(self) -> None:
        """Play the reward clip with its own soundtrack, replacing the mascot."""
        frames = cat_reward_frame_paths()
        if not frames:
            return
        self._cancel_cat_reward_idle()
        self._cancel_cat_reward_job()
        self._cancel_asian_mode_greeting_job()
        self._stop_assistant_voice()
        self._cancel_pending_assistant_voice_job()
        self._assistant_voice_pending = None
        self._cat_reward_playing = True
        self._cat_reward_frames = frames
        self._cat_reward_index = 0
        self._cat_reward_photo = None
        self._cat_reward_item = None
        # Show the character's window for the clip even if Mr. Papers was
        # hidden; he is hidden again as soon as the clip finishes.
        self._show_assistant_window()
        self._draw_assistant()
        # Nothing else in the app can play now, so this is the clip's own
        # audio track from the MP4.
        self._play_cat_reward_sound()
        if self._cat_reward_playing:
            try:
                self._cat_reward_job = self.after(
                    CAT_REWARD_FRAME_MS, self._advance_cat_reward_clip
                )
            except tk.TclError:
                self._cat_reward_job = None

    def _paint_cat_reward_frame(self) -> None:
        """Draw the current clip frame above the mascot on his canvas."""
        if not self._cat_reward_playing or not self._cat_reward_frames:
            return
        canvas = getattr(self, "assistant_canvas", None)
        if canvas is None:
            return
        index = max(0, min(self._cat_reward_index, len(self._cat_reward_frames) - 1))
        try:
            photo = tk.PhotoImage(file=self._cat_reward_frames[index])
        except tk.TclError:
            return
        self._cat_reward_photo = photo
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 1:
            width = self.px(ASSISTANT_WINDOW_WIDTH)
        if height <= 1:
            height = self.px(ASSISTANT_CANVAS_HEIGHT)
        geometry = getattr(self, "_assistant_geometry", None)
        if geometry is not None:
            ox, oy, k = geometry
            center_x = ox + 100.0 * k
            bottom = oy + 240.0 * k
        else:
            center_x = float(width) / 2.0
            bottom = float(height) - float(self.px(5))
        center_y = bottom - photo.height() / 2.0
        try:
            if self._cat_reward_item is not None:
                canvas.itemconfigure(self._cat_reward_item, image=photo)
                canvas.coords(self._cat_reward_item, center_x, center_y)
                canvas.tag_raise(CAT_REWARD_TAG)
            else:
                self._cat_reward_item = canvas.create_image(
                    center_x,
                    center_y,
                    image=photo,
                    anchor="center",
                    tags=(CAT_REWARD_TAG,),
                )
        except tk.TclError:
            self._cat_reward_item = None

    def _advance_cat_reward_clip(self) -> None:
        self._cat_reward_job = None
        if not self._cat_reward_playing:
            return
        if self._closing:
            self._finish_cat_reward_clip()
            return
        self._cat_reward_index += 1
        if self._cat_reward_index >= len(self._cat_reward_frames):
            self._finish_cat_reward_clip()
            return
        started = time.perf_counter()
        self._paint_cat_reward_frame()
        # Decoding a PNG frame takes part of the frame budget, so shorten
        # the wait by that time to keep the clip near its original 30 fps.
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        delay = max(1, int(round(CAT_REWARD_FRAME_MS - elapsed_ms)))
        try:
            self._cat_reward_job = self.after(delay, self._advance_cat_reward_clip)
        except tk.TclError:
            self._cat_reward_job = None

    def _finish_cat_reward_clip(self) -> None:
        self._cancel_cat_reward_job()
        self._cat_reward_playing = False
        self._stop_assistant_voice()
        self._cat_reward_photo = None
        self._cat_reward_item = None
        self._cat_reward_frames = []
        self._cat_reward_index = 0
        canvas = getattr(self, "assistant_canvas", None)
        if canvas is not None:
            try:
                canvas.delete(CAT_REWARD_TAG)
            except tk.TclError:
                pass
        if self._assistant_enabled:
            self._draw_assistant()
        else:
            window = getattr(self, "_assistant_window", None)
            if window is not None:
                try:
                    window.withdraw()
                except tk.TclError:
                    pass

    def _cancel_cat_reward_job(self) -> None:
        job = getattr(self, "_cat_reward_job", None)
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self._cat_reward_job = None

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
        self._set_text(
            self.count_label,
            f"{count} subject" if count == 1 else f"{count} subjects",
        )

        if self.courses:
            self.empty_label.place_forget()
        else:
            self.empty_label.place(relx=0.5, rely=0.58, anchor="center")

        self._update_result()
        self._update_action_buttons()
        # Wait for the user to stop editing before deciding to play the
        # reward clip; don't let the assistant start a voice clip that the
        # cat would immediately cut off.
        self._schedule_gpa_reward_check()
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

    def _open_cgpa_graph(self) -> None:
        """Open (or bring forward) the separate CGPA graph window."""
        window = getattr(self, "_cgpa_graph_window", None)
        if window is not None:
            try:
                if window.winfo_exists():
                    window.refresh()
                    window.deiconify()
                    window.lift()
                    window.focus_set()
                    return
            except tk.TclError:
                pass
            self._cgpa_graph_window = None
        try:
            self._cgpa_graph_window = CgpaGraphWindow(self)
        except tk.TclError:
            self._cgpa_graph_window = None

    def _refresh_cgpa_graph_window(self) -> None:
        """Redraw the graph window if it is open."""
        window = getattr(self, "_cgpa_graph_window", None)
        if window is None:
            return
        try:
            if not window.winfo_exists():
                self._cgpa_graph_window = None
                return
            window.refresh()
        except tk.TclError:
            self._cgpa_graph_window = None

    def _set_cumulative(self, value: float | None, note: str) -> None:
        self._cumulative_value = value
        self._animate_metric("cgpa", self.cgpa_value_label, value)
        self._set_text(self.cgpa_note_label, note)
        self._update_semester_summary()
        self._refresh_cgpa_graph_window()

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
        self._set_text(self.semester_summary_label, text)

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
            self._set_text(self.planner_note_label, "Plan ahead")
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
            self._set_text(self.planner_note_label, "4.00 = highest")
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
        self._set_text(
            self.target_semester_status_label, "", fg=self.theme.muted
        )
        self._set_text(
            self.target_semester_hero_label, "\u2014", fg=self.theme.muted
        )
        self._set_text(self.target_semester_hero_caption_label, "")
        self._set_text(
            self.target_semester_plan_label, detail, fg=self.theme.muted
        )
        self._set_text(self.target_cgpa_status_label, "", fg=self.theme.muted)
        self._set_text(
            self.target_cgpa_plan_label, "\u2014", fg=self.theme.muted
        )
        self._set_target_cgpa_row_visible(False)
        self._set_text(self.target_plan_hint_label, hint, fg=hint_color)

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
            self._refresh_cgpa_graph_window()
            return
        if not raw_target:
            self._reset_target_plan(
                TARGET_HINT_MISSING_TARGET,
                self.theme.danger_text,
                ("target",),
                TARGET_TILE_FIX,
            )
            self._refresh_cgpa_graph_window()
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
            self._refresh_cgpa_graph_window()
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
        self._set_text(
            self.target_semester_status_label,
            target_plan_status_label(semester_plan),
            fg=color,
        )
        self._set_text(self.target_semester_hero_label, hero, fg=color)
        self._set_text(self.target_semester_hero_caption_label, caption)
        self._set_text(
            self.target_semester_plan_label,
            describe_target_plan_tile(semester_plan),
            fg=self.theme.ink,
        )
        # The CGPA plan only adds information once another semester exists.
        if archived:
            self._set_text(
                self.target_cgpa_status_label,
                target_plan_status_label(cgpa_plan),
                fg=self._plan_color(cgpa_plan),
            )
            self._set_text(
                self.target_cgpa_plan_label,
                describe_target_plan(cgpa_plan),
                fg=self.theme.ink,
            )
        else:
            self._set_text(
                self.target_cgpa_status_label, "", fg=self.theme.muted
            )
            self._set_text(
                self.target_cgpa_plan_label, "\u2014", fg=self.theme.muted
            )
        self._set_target_cgpa_row_visible(bool(archived))
        self._set_text(
            self.target_plan_hint_label, TARGET_HINT_VALID, fg=self.theme.muted
        )
        self._refresh_cgpa_graph_window()

    def _copy_summary(self) -> None:
        if not self.courses:
            self._set_feedback(
                "Add at least one subject before copying a summary.", error=True
            )
            self._update_assistant("copy_empty")
            return
        summary = (
            format_summary_zh(self.courses)
            if self._asian_mode
            else format_summary(self.courses)
        )
        if self._cumulative_value is not None:
            if self._asian_mode:
                summary += (
                    f"\n\n\u7d2f\u8ba1\u7ee9\u70b9\uff1a"
                    f"{self._cumulative_value:.2f} / 4.00"
                )
            else:
                summary += (
                    f"\n\nCumulative GPA: {self._cumulative_value:.2f} / 4.00"
                )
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
            title=self._localize(f"Export {semester.name} as CSV"),
            defaultextension=".csv",
            initialfile=f"{safe_name}_gpa.csv",
            filetypes=[
                (self._localize("CSV files"), "*.csv"),
                (self._localize("All files"), "*.*"),
            ],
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
            title=self._localize("Export all semesters as CSV"),
            defaultextension=".csv",
            initialfile="all_semesters_gpa.csv",
            filetypes=[
                (self._localize("CSV files"), "*.csv"),
                (self._localize("All files"), "*.*"),
            ],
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
        self._assistant_import_from_empty = False
        semester = self._active_semester
        path = filedialog.askopenfilename(
            parent=self,
            title=self._localize("Import CSV"),
            filetypes=[
                (self._localize("CSV files"), "*.csv"),
                (self._localize("All files"), "*.*"),
            ],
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
                self._localize("Import CSV"),
                self._localize(
                    f"Replace the {replaced} {old_word} in {semester.name} "
                    f"with the {new_count} {new_word} from {filename}?\n\n"
                    "You can undo this with Ctrl+Z."
                ),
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
        self._assistant_import_from_empty = replaced == 0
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
        self._assistant_import_from_empty = False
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
                self._localize("Import all semesters"),
                self._localize(
                    f"Replace all {current_count} {old_sem_word} "
                    f"({current_subjects} {old_subj_word}) with the "
                    f"{new_count} {new_sem_word} "
                    f"({new_subjects} {new_subj_word}) from {filename}?\n\n"
                    "You can undo this with Ctrl+Z."
                ),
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
        self._assistant_import_from_empty = current_subjects == 0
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
