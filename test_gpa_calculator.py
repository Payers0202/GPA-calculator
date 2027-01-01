"""Tests for the GPA Calculator."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import tkinter as tk
import tkinter.font as tkfont
import types
import unittest
import wave
from tkinter import ttk
from unittest.mock import Mock, patch

from gpa_calculator import (
    APP_AUTHOR,
    APP_CREDIT,
    APP_CREDIT_ZH,
    APP_NAME,
    APP_NAME_ZH,
    APP_VERSION,
    ASSISTANT_CANVAS_HEIGHT,
    ASSISTANT_MASCOT_HEIGHT,
    ASSISTANT_NAME,
    ASSISTANT_NAME_ZH,
    ASSISTANT_POSE_CROSS,
    ASSISTANT_POSE_SMUG,
    ASSISTANT_POSE_THINK,
    ASSISTANT_POSE_THUMBS,
    ASSISTANT_POSE_TIP,
    ASSISTANT_POSE_WAVE,
    ASSISTANT_PRIVATE_KEYS,
    ASSISTANT_PRIVATE_SPOT,
    ASSISTANT_STRICT_KEY,
    ASSISTANT_TIPS,
    ASSISTANT_TIPS_ZH,
    ASSISTANT_TOUR,
    ASSISTANT_VERDICT_EVENTS,
    ASSISTANT_VERDICT_TEMPLATES,
    ASSISTANT_VERDICT_TEMPLATES_ZH,
    ASSISTANT_WINDOW_WIDTH,
    CGPA_HINT_NO_GRADES,
    CGPA_HINT_NO_SEMESTER,
    CAT_REWARD_TAG,
    DARK_THEME,
    DEFAULT_FIRST_SEMESTER_NAME,
    ECTS_NOTICE,
    ECTS_NOTICE_TEXT,
    GRADE_BANDS,
    GRADE_CODES,
    GRADE_HELP,
    GRADE_OPTIONS,
    LIGHT_THEME,
    MAX_SEMESTER_NAME_LENGTH,
    MAX_SUBJECT_NAME_LENGTH,
    MODE_GRADE,
    MODE_SCORE,
    NA_GRADE_BAND,
    PLANNER_SCALE,
    PLANNER_TARGET,
    PREVIEW_HINT_GRADE,
    PREVIEW_HINT_SCORE,
    TARGET_ACHIEVED,
    TARGET_EMPTY,
    TARGET_HINT_DEFAULT,
    TARGET_HINT_EMPTY,
    TARGET_HINT_MISSING_TARGET,
    TARGET_HINT_VALID,
    TARGET_QUICK_PICKS,
    TARGET_TILE_EMPTY,
    TARGET_TILE_FIX,
    TARGET_IMPOSSIBLE,
    TARGET_NOT_ENOUGH,
    TARGET_REACHABLE,
    TARGET_SECURED,
    THEME_DARK,
    THEME_LIGHT,
    TYPICAL_ECTS_PER_SEMESTER,
    THEMES,
    CatalogCourse,
    CgpaPoint,
    Course,
    ProjectedSemester,
    GpaCalculatorApp,
    GpaResult,
    InputError,
    Semester,
    TargetPlan,
    Theme,
    AssistantTip,
    assistant_verdict,
    assistant_verdict_band,
    assistant_verdict_is_compliment,
    assistant_verdict_zh,
    assistant_voice_duration_ms,
    assistant_voice_path,
    asian_mode_sound_duration_ms,
    asian_mode_sound_path,
    startup_sound_duration_ms,
    startup_sound_path,
    calculate_gpa,
    cat_reward_frame_paths,
    cat_reward_sound_path,
    cgpa_credit_totals,
    cgpa_history,
    combine_semester_results,
    course_catalog_matches,
    courses_from_csv,
    courses_to_csv,
    create_course,
    create_course_from_grade,
    default_semester_name,
    default_session_path,
    describe_semester_plan,
    describe_target_plan,
    describe_target_plan_tile,
    find_catalog_course,
    format_number,
    format_summary,
    format_summary_zh,
    get_grade_band,
    grade_for_score,
    load_course_catalog,
    load_session,
    localize_zh,
    next_default_semester_name,
    next_default_subject_name,
    normalise_semester_name,
    normalise_subject_name,
    parse_credits,
    project_target_semesters,
    split_remaining_ects,
    parse_grade,
    parse_remaining_ects,
    parse_score,
    parse_target_gpa,
    plan_target_gpa,
    read_csv_text,
    rounded_rect_points,
    semester_to_session_dict,
    semesters_from_csv,
    semesters_to_csv,
    session_courses,
    session_semesters,
    target_plan_hero,
    target_plan_status_label,
)


class GradeScaleTests(unittest.TestCase):
    def test_every_table_row_maps_to_the_expected_band(self) -> None:
        cases = (
            (100, "AA", 4.0, "A"),
            (90, "AA", 4.0, "A"),
            (89, "BA", 3.5, "B*"),
            (85, "BA", 3.5, "B*"),
            (84, "BB", 3.0, "B*"),
            (80, "BB", 3.0, "B*"),
            (79, "CB", 2.5, "C*"),
            (75, "CB", 2.5, "C*"),
            (74, "CC", 2.0, "C*"),
            (70, "CC", 2.0, "C*"),
            (69, "DC", 1.5, "D"),
            (60, "DC", 1.5, "D"),
            (59, "DD", 1.0, "E"),
            (50, "DD", 1.0, "E"),
            (49, "FF", 0.0, "F"),
            (0, "FF", 0.0, "F"),
        )
        for score, grade, coefficient, ects in cases:
            with self.subTest(score=score):
                band = grade_for_score(score)
                self.assertEqual(band.grade, grade)
                self.assertEqual(band.coefficient, coefficient)
                self.assertEqual(band.ects_grade, ects)

    def test_decimal_scores_fall_in_the_lower_band(self) -> None:
        cases = (
            (95.5, "AA"),
            (89.5, "BA"),
            (84.99, "BB"),
            (79.5, "CB"),
            (74.5, "CC"),
            (69.5, "DC"),
            (59.5, "DD"),
            (49.99, "FF"),
        )
        for score, expected_grade in cases:
            with self.subTest(score=score):
                self.assertEqual(grade_for_score(score).grade, expected_grade)

    def test_grade_bands_match_the_supplied_table(self) -> None:
        self.assertEqual(
            [
                (b.score_label, b.grade, b.coefficient, b.ects_grade)
                for b in GRADE_BANDS
            ],
            [
                ("90\u2013100", "AA", 4.0, "A"),
                ("85\u201389", "BA", 3.5, "B*"),
                ("80\u201384", "BB", 3.0, "B*"),
                ("75\u201379", "CB", 2.5, "C*"),
                ("70\u201374", "CC", 2.0, "C*"),
                ("60\u201369", "DC", 1.5, "D"),
                ("50\u201359", "DD", 1.0, "E"),
                ("49 & below", "FF", 0.0, "F"),
            ],
        )

    def test_grade_codes_are_in_table_order(self) -> None:
        self.assertEqual(
            GRADE_CODES,
            ("AA", "BA", "BB", "CB", "CC", "DC", "DD", "FF", "NA"),
        )

    def test_na_is_a_zero_coefficient_grade_like_ff(self) -> None:
        na = get_grade_band("NA")
        ff = get_grade_band("FF")
        self.assertEqual(na, NA_GRADE_BAND)
        self.assertEqual(na.coefficient, ff.coefficient)
        self.assertEqual(na.coefficient, 0.0)
        self.assertEqual(na.ects_grade, ff.ects_grade)
        self.assertEqual(na.ects_grade, "F")
        self.assertNotIn(NA_GRADE_BAND, GRADE_BANDS)
        self.assertIn(NA_GRADE_BAND, GRADE_OPTIONS)
        self.assertEqual(parse_grade("na").grade, "NA")
        result = calculate_gpa([Course("Lab", "NA", 4), Course("Math", "AA", 4)])
        self.assertEqual(result.total_credits, 8.0)
        self.assertEqual(result.total_quality_points, 16.0)
        self.assertAlmostEqual(result.gpa, 2.0)
        self.assertEqual(Course("Lab", "na", 4).quality_points, 0.0)

    def test_grade_lookup_is_case_insensitive_and_trims_spaces(self) -> None:
        cases = (
            ("AA", "AA", 4.0, "A"),
            (" ba ", "BA", 3.5, "B*"),
            ("Bb", "BB", 3.0, "B*"),
            ("cb", "CB", 2.5, "C*"),
            ("CC", "CC", 2.0, "C*"),
            ("dc", "DC", 1.5, "D"),
            ("DD", "DD", 1.0, "E"),
            (" ff", "FF", 0.0, "F"),
            ("Na", "NA", 0.0, "F"),
            (" na ", "NA", 0.0, "F"),
        )
        for raw, grade, coefficient, ects in cases:
            with self.subTest(raw=raw):
                band = get_grade_band(raw)
                self.assertEqual(band.grade, grade)
                self.assertEqual(band.coefficient, coefficient)
                self.assertEqual(band.ects_grade, ects)

    def test_invalid_score_values_are_rejected(self) -> None:
        for bad_score in (-0.01, 100.01, float("nan"), float("inf"), "85", None, True):
            with self.subTest(score=bad_score):
                with self.assertRaises(ValueError):
                    grade_for_score(bad_score)  # type: ignore[arg-type]

    def test_invalid_grade_codes_are_rejected(self) -> None:
        for bad_grade in (
            "", "   ", "A", "AB", "BC", "90", "4.0", "N/A", "N", None, 3
        ):
            with self.subTest(grade=bad_grade):
                with self.assertRaises(ValueError):
                    get_grade_band(bad_grade)  # type: ignore[arg-type]


class InputValidationTests(unittest.TestCase):
    def test_valid_grade_text(self) -> None:
        self.assertEqual(parse_grade("BA").grade, "BA")
        self.assertEqual(parse_grade(" bb ").grade, "BB")
        self.assertEqual(parse_grade("ff").coefficient, 0.0)

    def test_missing_grade_text(self) -> None:
        for raw in ("", "   "):
            with self.subTest(raw=raw):
                with self.assertRaises(InputError) as caught:
                    parse_grade(raw)
                self.assertEqual(str(caught.exception), "Predicted grade is required.")
                self.assertEqual(caught.exception.field, "grade")

    def test_invalid_grade_text(self) -> None:
        for raw in ("A", "AB", "AC", "90", "4.0", "XYZ"):
            with self.subTest(raw=raw):
                with self.assertRaises(InputError) as caught:
                    parse_grade(raw)
                self.assertEqual(str(caught.exception), GRADE_HELP)
                self.assertEqual(caught.exception.field, "grade")

    def test_valid_score_text(self) -> None:
        self.assertEqual(parse_score(" 85 "), 85.0)
        self.assertEqual(parse_score("89.5"), 89.5)
        self.assertEqual(parse_score("0"), 0.0)
        self.assertEqual(parse_score("100"), 100.0)

    def test_invalid_score_text(self) -> None:
        for raw in ("", "   ", "abc", "nan", "inf", "101", "-0.1"):
            with self.subTest(raw=raw):
                with self.assertRaises(InputError) as caught:
                    parse_score(raw)
                self.assertEqual(caught.exception.field, "score")

    def test_valid_credit_text(self) -> None:
        self.assertEqual(parse_credits("3"), 3.0)
        self.assertEqual(parse_credits(" 1.5 "), 1.5)
        self.assertEqual(parse_credits("30"), 30.0)
        # 0 is allowed for subjects that should not count toward the GPA.
        self.assertEqual(parse_credits("0"), 0.0)
        self.assertEqual(parse_credits(" 0.0 "), 0.0)
        # "-0" is mathematically zero, so it is accepted and normalised.
        neg_zero = parse_credits("-0")
        self.assertEqual(neg_zero, 0.0)
        self.assertFalse(str(neg_zero).startswith("-"))
        self.assertEqual(str(Course("Seminar", "AA", -0.0).quality_points), "0.0")

    def test_invalid_credit_text(self) -> None:
        for raw in ("", "abc", "nan", "inf", "-0.1", "-3", "30.1"):
            with self.subTest(raw=raw):
                with self.assertRaises(InputError) as caught:
                    parse_credits(raw)
                self.assertEqual(caught.exception.field, "credits")

        with self.assertRaises(InputError) as caught:
            parse_credits("-3")
        self.assertEqual(str(caught.exception), "ECTS value cannot be negative.")

    def test_subject_name_is_cleaned_and_has_a_fallback(self) -> None:
        self.assertEqual(normalise_subject_name("  Calculus \t I  "), "Calculus I")
        self.assertEqual(normalise_subject_name("   ", "Subject 2"), "Subject 2")
        self.assertEqual(normalise_subject_name("", ""), "Subject")
        self.assertEqual(
            normalise_subject_name("A" * MAX_SUBJECT_NAME_LENGTH),
            "A" * MAX_SUBJECT_NAME_LENGTH,
        )

    def test_overlong_subject_name_is_rejected(self) -> None:
        with self.assertRaises(InputError) as caught:
            normalise_subject_name("A" * (MAX_SUBJECT_NAME_LENGTH + 1))
        self.assertEqual(caught.exception.field, "name")

    def test_create_course_from_score(self) -> None:
        course = create_course("  Calculus I ", " 88 ", " 4.5 ", "Subject 1")
        self.assertEqual(course.name, "Calculus I")
        self.assertEqual(course.grade, "BA")
        self.assertEqual(course.credits, 4.5)
        self.assertEqual(course.band.grade, "BA")
        self.assertEqual(course.quality_points, 15.75)

    def test_create_course_from_grade(self) -> None:
        course = create_course_from_grade("  Calculus I ", " ba ", " 4.5 ", "Subject 1")
        self.assertEqual(course.name, "Calculus I")
        self.assertEqual(course.grade, "BA")
        self.assertEqual(course.credits, 4.5)
        self.assertEqual(course.band.coefficient, 3.5)
        self.assertEqual(course.band.ects_grade, "B*")
        self.assertEqual(course.quality_points, 15.75)

    def test_create_course_uses_fallback_name(self) -> None:
        self.assertEqual(create_course("   ", "90", "2", "Subject 3").name, "Subject 3")
        self.assertEqual(
            create_course_from_grade("", "AA", "2", "Subject 4").name, "Subject 4"
        )

    def test_create_course_reports_the_first_invalid_field(self) -> None:
        with self.assertRaises(InputError) as caught:
            create_course("", "", "3")
        self.assertEqual(caught.exception.field, "score")

        with self.assertRaises(InputError) as caught:
            create_course("Math", "85", "")
        self.assertEqual(caught.exception.field, "credits")

        with self.assertRaises(InputError) as caught:
            create_course_from_grade("", "", "3")
        self.assertEqual(caught.exception.field, "grade")

        with self.assertRaises(InputError) as caught:
            create_course_from_grade("Math", "BA", "")
        self.assertEqual(caught.exception.field, "credits")

    def test_course_normalises_grade(self) -> None:
        self.assertEqual(Course("Test", " ba ", 3).grade, "BA")

    def test_create_course_with_zero_credits(self) -> None:
        from_grade = create_course_from_grade("Seminar", "AA", "0")
        self.assertEqual(from_grade.credits, 0.0)
        self.assertEqual(from_grade.quality_points, 0.0)

        from_score = create_course("Seminar", "95", "0")
        self.assertEqual(from_score.grade, "AA")
        self.assertEqual(from_score.credits, 0.0)
        self.assertEqual(from_score.quality_points, 0.0)

    def test_course_rejects_invalid_values(self) -> None:
        for args in (
            ("Test", "ZZ", 3),
            ("Test", "", 3),
            ("Test", "AA", -0.01),
            ("Test", "BA", -2),
            ("Test", "BB", 31),
            ("Test", "CB", float("nan")),
            ("Test", "CC", True),
        ):
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    Course(*args)  # type: ignore[arg-type]


class GpaCalculationTests(unittest.TestCase):
    def test_single_subject(self) -> None:
        result = calculate_gpa([Course("Calculus", "AA", 3)])
        self.assertEqual(result.gpa, 4.0)
        self.assertEqual(result.total_credits, 3)
        self.assertEqual(result.total_quality_points, 12.0)

    def test_credit_weighted_example_from_readme(self) -> None:
        courses = [
            Course("Calculus", "BA", 4),  # 3.5 x 4 = 14.0
            Course("Physics", "BB", 3),  # 3.0 x 3 = 9.0
            Course("Writing", "CC", 2),  # 2.0 x 2 = 4.0
        ]
        result = calculate_gpa(courses)
        self.assertAlmostEqual(result.total_credits, 9.0)
        self.assertAlmostEqual(result.total_quality_points, 27.0)
        self.assertAlmostEqual(result.gpa, 3.0)

    def test_credits_change_the_result(self) -> None:
        # AA (4.0) in a 2-credit course and FF (0.0) in a 4-credit course.
        result = calculate_gpa([Course("Easy", "AA", 2), Course("Hard", "FF", 4)])
        self.assertAlmostEqual(result.total_credits, 6.0)
        self.assertAlmostEqual(result.total_quality_points, 8.0)
        self.assertAlmostEqual(result.gpa, 8.0 / 6.0)

    def test_decimal_credits(self) -> None:
        # BA (3.5) x 1.5 = 5.25; DC (1.5) x 2.5 = 3.75.
        result = calculate_gpa([Course("A", "BA", 1.5), Course("B", "DC", 2.5)])
        self.assertAlmostEqual(result.total_credits, 4.0)
        self.assertAlmostEqual(result.total_quality_points, 9.0)
        self.assertAlmostEqual(result.gpa, 2.25)

    def test_lowest_and_highest_gpa(self) -> None:
        self.assertEqual(calculate_gpa([Course("Fail", "FF", 3)]).gpa, 0.0)
        self.assertEqual(calculate_gpa([Course("Top", "AA", 3)]).gpa, 4.0)

    def test_score_mode_and_grade_mode_courses_can_be_mixed(self) -> None:
        score_course = create_course("Physics", "81", "3")  # BB: 3.0 x 3 = 9.0
        grade_course = create_course_from_grade("Calculus", "BA", "4")  # 3.5 x 4 = 14.0
        result = calculate_gpa([score_course, grade_course])
        self.assertEqual(score_course.grade, "BB")
        self.assertEqual(grade_course.grade, "BA")
        self.assertAlmostEqual(result.total_credits, 7.0)
        self.assertAlmostEqual(result.total_quality_points, 23.0)
        self.assertAlmostEqual(result.gpa, 23.0 / 7.0)

    def test_zero_credit_course_has_no_quality_points(self) -> None:
        for grade in GRADE_CODES:
            with self.subTest(grade=grade):
                course = Course("Seminar", grade, 0)
                self.assertEqual(course.credits, 0.0)
                self.assertEqual(course.quality_points, 0.0)

    def test_zero_credit_courses_do_not_change_the_gpa(self) -> None:
        base = [
            Course("Calculus", "BA", 4),
            Course("Physics", "BB", 3),
            Course("Writing", "CC", 2),
        ]
        before = calculate_gpa(base)
        extras = [
            Course("Seminar", "AA", 0),  # would be a 4.0 if it counted
            Course("Workshop", "FF", 0),  # would be a 0.0 if it counted
            Course("Lab", "BA", 0),
        ]
        for extra in extras:
            with self.subTest(extra=extra.name):
                after = calculate_gpa([*base, extra])
                self.assertEqual(after.total_credits, before.total_credits)
                self.assertEqual(
                    after.total_quality_points, before.total_quality_points
                )
                self.assertEqual(after.gpa, before.gpa)
        self.assertAlmostEqual(before.gpa, 3.0)
        # Order does not matter either.
        self.assertEqual(calculate_gpa([*extras, *base]).gpa, before.gpa)

    def test_only_zero_credit_courses_have_no_defined_gpa(self) -> None:
        with self.assertRaises(ValueError):
            calculate_gpa([Course("Seminar", "AA", 0), Course("Lab", "BA", 0)])

    def test_empty_semester_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            calculate_gpa([])


class TranscriptRegressionTests(unittest.TestCase):
    """Regression checks modelled on a real transcript of record.

    The reference G.P.A equals sum(ECTS x coefficient) / sum(ECTS). Smaller
    local weekly credit hours (for example 0 for a course worth 2 ECTS, or 4
    for a course worth 6 ECTS) are NOT the weights the record uses, so they
    give a different, wrong result.
    """

    # (generic course code, grade, ECTS hours from the record)
    FIRST_SEMESTER = (
        ("C101", "BA", 2),  # 7.0 quality points
        ("C102", "AA", 2),  # 8.0
        ("C103", "AA", 2),  # 8.0
        ("C104", "AA", 5),  # 20.0
        ("C105", "AA", 3),  # 12.0
        ("C106", "AA", 4),  # 16.0
        ("C107", "AA", 5),  # 20.0
        ("C108", "AA", 5),  # 20.0
        ("C109", "CC", 2),  # 4.0
    )  # total 30 ECTS, 115.0 points, G.P.A 3.83
    SECOND_SEMESTER = (
        ("D201", "AA", 3),  # 12.0
        ("D202", "AA", 2),  # 8.0
        ("D203", "BA", 3),  # 10.5
        ("D204", "AA", 3),  # 12.0
        ("D205", "AA", 6),  # 24.0
        ("D206", "AA", 5),  # 20.0
        ("D207", "AA", 6),  # 24.0
        ("D208", "AA", 2),  # 8.0
    )  # total 30 ECTS, 118.5 points, G.P.A 3.95

    @staticmethod
    def courses(rows):
        return [create_course_from_grade(code, grade, str(ects)) for code, grade, ects in rows]

    def test_first_semester_matches_reference_gpa_3_83(self) -> None:
        result = calculate_gpa(self.courses(self.FIRST_SEMESTER))
        self.assertEqual(result.total_credits, 30.0)
        self.assertAlmostEqual(result.total_quality_points, 115.0)
        self.assertAlmostEqual(result.gpa, 115.0 / 30.0)
        self.assertEqual(f"{result.gpa:.2f}", "3.83")

    def test_second_semester_matches_reference_gpa_3_95(self) -> None:
        result = calculate_gpa(self.courses(self.SECOND_SEMESTER))
        self.assertEqual(result.total_credits, 30.0)
        self.assertAlmostEqual(result.total_quality_points, 118.5)
        self.assertAlmostEqual(result.gpa, 118.5 / 30.0)
        self.assertEqual(f"{result.gpa:.2f}", "3.95")

    def test_cumulative_matches_reference_cgpa_3_89(self) -> None:
        result = calculate_gpa(
            self.courses(self.FIRST_SEMESTER + self.SECOND_SEMESTER)
        )
        self.assertEqual(result.total_credits, 60.0)
        self.assertAlmostEqual(result.total_quality_points, 233.5)
        self.assertEqual(f"{result.gpa:.2f}", "3.89")

    def test_local_credit_hours_give_a_different_wrong_result(self) -> None:
        # Smaller local weekly hours (0 where the record shows 2 ECTS, 4
        # where it shows 6, ...) total 21 + 19 instead of 30 + 30 and do not
        # reproduce the reference GPA.
        first_local = (
            ("C101", "BA", 2), ("C102", "AA", 0), ("C103", "AA", 0),
            ("C104", "AA", 4), ("C105", "AA", 3), ("C106", "AA", 2),
            ("C107", "AA", 4), ("C108", "AA", 4), ("C109", "CC", 2),
        )
        second_local = (
            ("D201", "AA", 2), ("D202", "AA", 0), ("D203", "BA", 1),
            ("D204", "AA", 3), ("D205", "AA", 4), ("D206", "AA", 3),
            ("D207", "AA", 4), ("D208", "AA", 2),
        )
        first = calculate_gpa(self.courses(first_local))
        second = calculate_gpa(self.courses(second_local))
        self.assertEqual((first.total_credits, first.total_quality_points), (21, 79))
        self.assertEqual(f"{first.gpa:.2f}", "3.76")  # reference says 3.83
        self.assertEqual((second.total_credits, second.total_quality_points), (19, 75.5))
        self.assertEqual(f"{second.gpa:.2f}", "3.97")  # reference says 3.95


class HelperTests(unittest.TestCase):
    def test_next_default_subject_name(self) -> None:
        self.assertEqual(next_default_subject_name([]), "Subject 1")
        self.assertEqual(next_default_subject_name(["Subject 1"]), "Subject 2")
        self.assertEqual(
            next_default_subject_name(["Subject 1", "Subject 3"]), "Subject 2"
        )
        self.assertEqual(next_default_subject_name(["Subject 2"]), "Subject 1")

    def test_format_number(self) -> None:
        self.assertEqual(format_number(3.0), "3")
        self.assertEqual(format_number(3.50), "3.5")
        self.assertEqual(format_number(3.567), "3.57")
        self.assertEqual(format_number(0.0), "0")
        self.assertEqual(format_number(-0.001), "0")


class CourseCatalogTests(unittest.TestCase):
    """The optional course list behind the Course dropdown."""

    def sample_catalog(self) -> tuple[CatalogCourse, ...]:
        return (
            CatalogCourse("MTH201", "Differential Equations", 6.0),
            CatalogCourse("EEE204", "Electric Circuits", 4.5),
            CatalogCourse("MECC400", "E-Commerce", 5.0),
            CatalogCourse("MCT435", "Mechatronics", 0.0),
        )

    def test_bundled_catalog_is_complete_and_well_formed(self) -> None:
        catalog = load_course_catalog()
        self.assertEqual(len(catalog), 624)
        self.assertEqual(len({course.code for course in catalog}), 624)
        self.assertEqual(
            [course.code for course in catalog],
            sorted(course.code for course in catalog),
        )
        for course in catalog:
            with self.subTest(code=course.code):
                self.assertRegex(course.code, r"^[A-Z]{2,4}\d{2,3}$")
                self.assertTrue(course.name)
                self.assertEqual(course.name, " ".join(course.name.split()))
                self.assertGreaterEqual(course.ects, 0)
                self.assertLessEqual(course.ects, 30)
                self.assertLessEqual(len(course.subject), MAX_SUBJECT_NAME_LENGTH)
                self.assertTrue(course.choice.endswith(" ECTS)"))

    def test_bundled_catalog_uses_the_designated_ects_values(self) -> None:
        by_code = {course.code: course for course in load_course_catalog()}
        expected = {
            "MTH101": ("Calculus I", 5),
            "MTH201": ("Differential Equations", 6),
            "AIE204": ("Neural Computation", 4),
            "ENG101": ("English I", 4),  # the confirmed 3 local / 4 ECTS value
            "ECC103": ("Engineering Drawing I", 4),
            "ECC206": ("Statics", 7),
            "CSE445": ("Introduction to Machine Learning", 5),
            "ECC445": ("Introduction to Machine Learning", 5),
            "MCT435": ("Mechatronics", 0),
            "MCT411": ("Capstone Team Project", 12),
        }
        for code, (name, ects) in expected.items():
            with self.subTest(code=code):
                course = by_code[code]
                self.assertEqual(course.name, name)
                self.assertEqual(course.ects, ects)

        # Scraped anomalies from the source list are tidied up for the menu.
        self.assertEqual(by_code["BIOE400"].name, "Graduation Project I")
        self.assertEqual(
            by_code["BME427"].name, "Artificial Intelligence in Healthcare"
        )
        self.assertEqual(by_code["MSN101"].name,
            "Introduction to Materials Science and Nanotechnology Engineering")
        self.assertEqual(by_code["BME427"].ects, 5)
        self.assertEqual(by_code["MSN101"].ects, 4)
        for course in by_code.values():
            self.assertNotIn("class=", course.name)
            self.assertNotIn("Electi", course.name)

    def test_labels_show_the_ects_value(self) -> None:
        course = CatalogCourse("EEE204", "Electric Circuits", 4.5)
        self.assertEqual(course.subject, "EEE204 - Electric Circuits")
        self.assertEqual(course.choice, "EEE204 - Electric Circuits (4.5 ECTS)")
        whole = CatalogCourse("MTH201", "Differential Equations", 6.0)
        self.assertEqual(whole.choice, "MTH201 - Differential Equations (6 ECTS)")
        zero = CatalogCourse("MCT435", "Mechatronics", 0.0)
        self.assertEqual(zero.choice, "MCT435 - Mechatronics (0 ECTS)")

    def test_missing_or_broken_catalog_is_simply_empty(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(
                load_course_catalog(os.path.join(folder, "nope.csv")), ()
            )
            empty = os.path.join(folder, "empty.csv")
            with open(empty, "w", encoding="utf-8") as handle:
                handle.write("code,name,ects\n")
            self.assertEqual(load_course_catalog(empty), ())
            broken = os.path.join(folder, "broken.csv")
            with open(broken, "wb") as handle:
                handle.write(b"\xff\xfe\x00not a csv at all")
            self.assertEqual(load_course_catalog(broken), ())
            # A directory where a file was expected is not fatal either.
            self.assertEqual(load_course_catalog(folder), ())

    def test_loader_cleans_rows_skips_bad_ones_and_dedupes(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "catalog.csv")
            with open(path, "w", encoding="utf-8-sig", newline="") as handle:
                handle.write("code,name,ects,extra\n")
                handle.write("mth201,  Differential   Equations ,6,ignored\n")
                handle.write("MTH201,Duplicate,5,\n")
                handle.write("ENG101,English I,4.5,\n")
                handle.write("ZERO100,No Weight,0,\n")
                handle.write("BAD1,Not a number,abc,\n")
                handle.write("BAD2,Too heavy,30.5,\n")
                handle.write("BAD3,Negative,-1,\n")
                handle.write("BAD4,,3,\n")
                handle.write(",No Code,3,\n")
            catalog = load_course_catalog(path)
        self.assertEqual(
            catalog,
            (
                CatalogCourse("ENG101", "English I", 4.5),
                CatalogCourse("MTH201", "Differential Equations", 6.0),
                CatalogCourse("ZERO100", "No Weight", 0.0),
            ),
        )

    def test_filtering_finds_courses_by_words_code_or_ects(self) -> None:
        catalog = self.sample_catalog()
        self.assertEqual(course_catalog_matches(catalog, ""), list(catalog))
        self.assertEqual(course_catalog_matches(catalog, "   "), list(catalog))

        def codes(query: str) -> list[str]:
            return [course.code for course in course_catalog_matches(catalog, query)]

        self.assertEqual(codes("electric"), ["EEE204"])
        self.assertEqual(codes("circuits electric"), ["EEE204"])  # any order
        self.assertEqual(codes("MTH 201"), ["MTH201"])  # code split by a space
        self.assertEqual(codes("mth201"), ["MTH201"])
        self.assertEqual(codes("e-commerce"), ["MECC400"])
        self.assertEqual(codes("e commerce"), ["MECC400"])
        self.assertEqual(codes("4.5 ects"), ["EEE204"])
        self.assertEqual(codes("0 ects"), ["MCT435"])
        # A full dropdown label pasted back still finds its own course.
        self.assertEqual(codes("MTH201 - Differential Equations (6 ECTS)"), ["MTH201"])
        self.assertEqual(codes("electrical engineering"), [])
        # A pasted label whose ECTS was edited finds nothing: manual entry.
        self.assertEqual(codes("MTH201 - Differential Equations (5 ECTS)"), [])

    def test_find_catalog_course_accepts_code_subject_or_choice(self) -> None:
        catalog = self.sample_catalog()
        expected = catalog[0]
        for text in (
            "MTH201",
            "mth201",
            "MTH201 - Differential Equations",
            "  mth201 -   differential equations ",
            "MTH201 - Differential Equations (6 ECTS)",
        ):
            with self.subTest(text=text):
                self.assertEqual(find_catalog_course(catalog, text), expected)
        for text in ("", "   ", "MTH", "Differential Equations", "MTH20", "MTH999"):
            with self.subTest(text=text):
                self.assertIsNone(find_catalog_course(catalog, text))


class GuiSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.app = GpaCalculatorApp()
        except tk.TclError as exc:  # pragma: no cover - only on display-less systems
            self.skipTest(f"Tkinter display is unavailable: {exc}")
        self.app.withdraw()

    def tearDown(self) -> None:
        if getattr(self, "app", None) is not None:
            try:
                self.app.destroy()
            except tk.TclError:
                pass

    def switch_to(self, mode: str) -> None:
        if self.app.mode_var.get() != mode:
            if mode == MODE_GRADE:
                self.app.mode_grade_button.invoke()
            else:
                self.app.mode_score_button.invoke()

    def add_grade(self, name: str, grade: str, credits: str) -> None:
        self.switch_to(MODE_GRADE)
        self.app.name_var.set(name)
        self.app.grade_var.set(grade)
        self.app.credits_var.set(credits)
        self.app._add_course()

    def add_score(self, name: str, score: str, credits: str) -> None:
        self.switch_to(MODE_SCORE)
        self.app.name_var.set(name)
        self.app.score_var.set(score)
        self.app.credits_var.set(credits)
        self.app._add_course()

    def test_starts_empty_in_grade_mode(self) -> None:
        self.assertEqual(self.app.mode_var.get(), MODE_GRADE)
        self.assertEqual(self.app.input_label.cget("text"), "Predicted grade")
        self.assertEqual(self.app.grade_combo.winfo_manager(), "grid")
        self.assertEqual(self.app.score_entry.winfo_manager(), "")
        self.assertEqual(str(self.app.grade_combo.cget("state")), "normal")
        self.assertEqual(tuple(self.app.grade_combo.cget("values")), GRADE_CODES)
        self.assertEqual(self.app.feedback_label.cget("text"), PREVIEW_HINT_GRADE)

        self.assertEqual(self.app.courses, [])
        self.assertEqual(self.app.gpa_value_label.cget("text"), "\u2014")
        self.assertEqual(self.app.total_credits_label.cget("text"), "\u2014")
        self.assertEqual(self.app.total_points_label.cget("text"), "\u2014")
        self.assertEqual(self.app.count_label.cget("text"), "0 subjects")
        self.assertEqual(self.app.course_tree.get_children(), ())
        self.assertEqual(self.app.empty_label.winfo_manager(), "place")
        self.assertEqual(str(self.app.remove_button.cget("state")), "disabled")
        self.assertEqual(str(self.app.clear_button.cget("state")), "disabled")

    def test_mode_toggle_switches_inputs_and_clears_the_old_value(self) -> None:
        self.app.grade_var.set("BA")
        self.assertIn("Predicted grade: BA", self.app.feedback_label.cget("text"))

        # Clicking the already-selected mode keeps what the user typed.
        self.app.mode_grade_button.invoke()
        self.assertEqual(self.app.grade_var.get(), "BA")

        self.app.mode_score_button.invoke()
        self.assertEqual(self.app.mode_var.get(), MODE_SCORE)
        self.assertEqual(self.app.grade_var.get(), "")
        self.assertEqual(self.app.score_var.get(), "")
        self.assertEqual(self.app.grade_combo.winfo_manager(), "")
        self.assertEqual(self.app.score_entry.winfo_manager(), "grid")
        self.assertEqual(self.app.input_label.cget("text"), "Predicted score (0\u2013100)")
        self.assertEqual(self.app.feedback_label.cget("text"), PREVIEW_HINT_SCORE)
        self.assertNotIn("highlight", self.app.scale_tree.item("BA", "tags"))

        self.app.score_var.set("89")
        self.assertIn("Predicted grade: BA", self.app.feedback_label.cget("text"))
        self.assertIn("highlight", self.app.scale_tree.item("BA", "tags"))

        self.app.mode_grade_button.invoke()
        self.assertEqual(self.app.mode_var.get(), MODE_GRADE)
        self.assertEqual(self.app.score_var.get(), "")
        self.assertEqual(self.app.grade_var.get(), "")
        self.assertEqual(self.app.input_label.cget("text"), "Predicted grade")
        self.assertEqual(self.app.grade_combo.winfo_manager(), "grid")
        self.assertEqual(self.app.score_entry.winfo_manager(), "")
        self.assertEqual(self.app.feedback_label.cget("text"), PREVIEW_HINT_GRADE)

    def test_grade_mode_preview_highlights_matching_scale_row(self) -> None:
        self.app.grade_var.set("BA")
        feedback = self.app.feedback_label.cget("text")
        self.assertIn("Predicted grade: BA (3.5)", feedback)
        self.assertIn("ECTS: B*", feedback)
        self.assertIn("Score: 85\u201389", feedback)
        self.assertIn("highlight", self.app.scale_tree.item("BA", "tags"))
        self.assertEqual(tuple(self.app.scale_tree.item("AA", "tags")), ())

        self.app.grade_var.set("cb")
        self.assertIn("Predicted grade: CB (2.5)", self.app.feedback_label.cget("text"))
        self.assertIn("highlight", self.app.scale_tree.item("CB", "tags"))
        self.assertEqual(tuple(self.app.scale_tree.item("BA", "tags")), ())

        self.app.grade_var.set("")
        self.assertEqual(self.app.feedback_label.cget("text"), PREVIEW_HINT_GRADE)
        self.assertNotIn("highlight", self.app.scale_tree.item("CB", "tags"))

        self.app.grade_var.set("ZZ")
        self.assertEqual(self.app.feedback_label.cget("text"), GRADE_HELP)
        for code in GRADE_CODES:
            self.assertNotIn("highlight", self.app.scale_tree.item(code, "tags"))

    def test_typed_grades_autocorrect_and_na_counts_like_ff(self) -> None:
        app = self.app
        self.assertEqual(str(app.grade_combo.cget("state")), "normal")

        # Lowercase letters are corrected to the matching grade code.
        app.grade_var.set("aa")
        self.assertEqual(app.grade_var.get(), "AA")
        self.assertIn("Predicted grade: AA (4.0)", app.feedback_label.cget("text"))
        self.assertIn("highlight", app.scale_tree.item("AA", "tags"))

        app.grade_var.set(" bb ")
        self.assertEqual(app.grade_var.get(), "BB")
        app.grade_var.set("na")
        self.assertEqual(app.grade_var.get(), "NA")
        feedback = app.feedback_label.cget("text")
        self.assertIn("Predicted grade: NA (0.0)", feedback)
        self.assertIn("ECTS: F", feedback)
        self.assertIn("Counts like FF", feedback)
        self.assertIn("highlight", app.scale_tree.item("NA", "tags"))

        # Typing an unknown code is not guessed at: it stays as typed and is
        # rejected both by the preview and by Add subject.
        app.name_var.set("History")
        app.credits_var.set("4")
        app.grade_var.set("zz")
        self.assertEqual(app.grade_var.get(), "zz")
        self.assertEqual(app.feedback_label.cget("text"), GRADE_HELP)
        self.assertEqual(tuple(app.scale_tree.item("NA", "tags")), ())
        app._add_course()
        self.assertEqual(app.courses, [])
        self.assertEqual(app.feedback_label.cget("text"), GRADE_HELP)
        self.assertEqual(app.grade_var.get(), "zz")

        # NA is added and counts exactly like FF (zero quality points).
        app.grade_var.set("na")
        app._add_course()
        self.add_grade("Math", "aa", "4")
        self.assertEqual([c.grade for c in app.courses], ["NA", "AA"])
        self.assertEqual(app.course_tree.item("0", "values")[1], "NA")
        self.assertEqual(app.course_tree.item("0", "values")[3], "0.0")
        self.assertEqual(app.course_tree.item("0", "values")[4], "F")
        self.assertEqual(app.gpa_value_label.cget("text"), "2.00")
        self.assertEqual(app.total_points_label.cget("text"), "16.00")

    def test_score_mode_preview_highlights_matching_scale_row(self) -> None:
        self.app.mode_score_button.invoke()

        self.app.score_var.set("77")
        self.assertIn("Predicted grade: CB (2.5)", self.app.feedback_label.cget("text"))
        self.assertIn("ECTS: C*", self.app.feedback_label.cget("text"))
        self.assertIn("highlight", self.app.scale_tree.item("CB", "tags"))
        self.assertEqual(tuple(self.app.scale_tree.item("AA", "tags")), ())

        self.app.score_var.set("89.5")
        self.assertIn("Predicted grade: BA (3.5)", self.app.feedback_label.cget("text"))
        self.assertIn("highlight", self.app.scale_tree.item("BA", "tags"))
        self.assertEqual(tuple(self.app.scale_tree.item("CB", "tags")), ())

        self.app.score_var.set("")
        self.assertEqual(self.app.feedback_label.cget("text"), PREVIEW_HINT_SCORE)
        self.assertNotIn("highlight", self.app.scale_tree.item("BA", "tags"))

    def test_adding_courses_in_grade_mode_updates_table_and_gpa(self) -> None:
        self.add_grade("Calculus", "BA", "4")
        self.add_grade("Physics", "BB", "3")

        self.assertEqual(len(self.app.courses), 2)
        self.assertEqual(self.app.course_tree.get_children(), ("0", "1"))
        self.assertEqual(
            self.app.course_tree.item("0", "values"),
            ("Calculus", "BA", "4", "3.5", "B*", "14.00"),
        )
        self.assertEqual(
            self.app.course_tree.item("1", "values"),
            ("Physics", "BB", "3", "3.0", "B*", "9.00"),
        )
        self.assertEqual(self.app.gpa_value_label.cget("text"), "3.29")
        self.assertEqual(self.app.total_credits_label.cget("text"), "7")
        self.assertEqual(self.app.total_points_label.cget("text"), "23.00")
        self.assertEqual(self.app.count_label.cget("text"), "2 subjects")
        self.assertEqual(self.app.empty_label.winfo_manager(), "")
        self.assertEqual(str(self.app.clear_button.cget("state")), "normal")

        # Inputs and the grade preview are cleared after a successful add.
        self.assertEqual(self.app.name_var.get(), "")
        self.assertEqual(self.app.grade_var.get(), "")
        self.assertEqual(self.app.score_var.get(), "")
        self.assertEqual(self.app.credits_var.get(), "")
        self.assertIn("Added!", self.app.feedback_label.cget("text"))
        self.assertNotIn("highlight", self.app.scale_tree.item("BA", "tags"))

    def test_adding_courses_in_score_mode_gives_the_same_results(self) -> None:
        self.add_score("Calculus", "88", "4")
        self.add_score("Physics", "81", "3")

        self.assertEqual(
            self.app.course_tree.item("0", "values"),
            ("Calculus", "BA \u00b7 88", "4", "3.5", "B*", "14.00"),
        )
        self.assertEqual(
            self.app.course_tree.item("1", "values"),
            ("Physics", "BB \u00b7 81", "3", "3.0", "B*", "9.00"),
        )
        self.assertEqual(self.app.gpa_value_label.cget("text"), "3.29")
        self.assertEqual(self.app.score_var.get(), "")
        self.assertEqual(self.app.grade_var.get(), "")

    def test_modes_can_be_mixed_in_the_same_semester(self) -> None:
        self.add_grade("Calculus", "BA", "4")  # 14.0 quality points
        self.add_score("Physics", "81", "3")  # BB: 9.0
        self.add_grade("Writing", "CC", "2")  # 4.0
        self.add_score("Lab", "91", "1")  # AA: 4.0

        self.assertEqual(len(self.app.courses), 4)
        self.assertEqual(
            [course.grade for course in self.app.courses], ["BA", "BB", "CC", "AA"]
        )
        self.assertEqual(self.app.total_credits_label.cget("text"), "10")
        self.assertEqual(self.app.total_points_label.cget("text"), "31.00")
        self.assertEqual(self.app.gpa_value_label.cget("text"), "3.10")

    def test_blank_subject_names_get_defaults(self) -> None:
        self.add_grade("", "AA", "2")
        self.add_score("   ", "85", "3")
        self.assertEqual([c.name for c in self.app.courses], ["Subject 1", "Subject 2"])

    def test_missing_and_invalid_grade_show_errors(self) -> None:
        self.add_grade("Subject", "ZZ", "3")
        self.assertEqual(self.app.feedback_label.cget("text"), GRADE_HELP)
        self.assertEqual(self.app.courses, [])

        self.add_grade("Subject", "", "3")
        self.assertEqual(
            self.app.feedback_label.cget("text"), "Predicted grade is required."
        )
        self.assertEqual(self.app.courses, [])

    def test_invalid_credits_in_grade_mode_shows_an_error(self) -> None:
        self.add_grade("Bad subject", "BB", "-1")

        self.assertEqual(self.app.courses, [])
        self.assertEqual(
            self.app.feedback_label.cget("text"), "ECTS value cannot be negative."
        )
        self.assertEqual(self.app.gpa_value_label.cget("text"), "\u2014")

        # Editing the credits clears the error; a valid add then succeeds.
        self.app.credits_var.set("3")
        self.assertIn("Predicted grade: BB", self.app.feedback_label.cget("text"))
        self.app._add_course()
        self.assertEqual(len(self.app.courses), 1)
        self.assertEqual(self.app.gpa_value_label.cget("text"), "3.00")

    def test_invalid_score_and_missing_fields_are_rejected(self) -> None:
        self.add_score("Subject", "101", "3")
        self.assertEqual(
            self.app.feedback_label.cget("text"),
            "Predicted score must be between 0 and 100.",
        )
        self.assertEqual(self.app.courses, [])

        self.add_score("Subject", "", "3")
        self.assertEqual(
            self.app.feedback_label.cget("text"), "Predicted score is required."
        )
        self.assertEqual(self.app.courses, [])

        self.add_score("Subject", "75", "")
        self.assertEqual(
            self.app.feedback_label.cget("text"), "ECTS value is required."
        )
        self.assertEqual(self.app.courses, [])

        self.add_score("Subject", "75", "-0.5")
        self.assertEqual(
            self.app.feedback_label.cget("text"), "ECTS value cannot be negative."
        )
        self.assertEqual(self.app.courses, [])

    def test_selected_row_is_highlighted_and_enables_remove(self) -> None:
        self.add_grade("Calculus", "BA", "4")
        self.app.update()

        self.app.course_tree.selection_set("0")
        self.app.update()

        self.assertIn("selected", self.app.course_tree.item("0", "tags"))
        self.assertEqual(str(self.app.remove_button.cget("state")), "normal")

    def test_remove_selected_and_clear_all(self) -> None:
        self.add_grade("Calculus", "BA", "4")
        self.add_score("Physics", "81", "3")

        self.app.course_tree.selection_set("0")
        self.app._remove_selected()
        self.assertEqual([c.name for c in self.app.courses], ["Physics"])
        self.assertEqual(self.app.gpa_value_label.cget("text"), "3.00")
        self.assertEqual(self.app.total_credits_label.cget("text"), "3")
        self.assertEqual(self.app.course_tree.selection(), ())
        self.assertEqual(str(self.app.remove_button.cget("state")), "disabled")

        with patch("gpa_calculator.messagebox.askyesno", return_value=False):
            self.app._clear_all()
        self.assertEqual(len(self.app.courses), 1)

        with patch("gpa_calculator.messagebox.askyesno", return_value=True):
            self.app._clear_all()
        self.assertEqual(self.app.courses, [])
        self.assertEqual(self.app.gpa_value_label.cget("text"), "\u2014")
        self.assertEqual(self.app.total_credits_label.cget("text"), "\u2014")
        self.assertEqual(self.app.total_points_label.cget("text"), "\u2014")
        self.assertEqual(self.app.count_label.cget("text"), "0 subjects")
        self.assertEqual(self.app.empty_label.winfo_manager(), "place")
        self.assertEqual(str(self.app.clear_button.cget("state")), "disabled")

    def test_decimal_credits_are_weighted_correctly(self) -> None:
        self.add_grade("Math", "AA", "3")
        self.add_grade("Lab", "BB", "1.5")
        self.assertEqual(self.app.total_credits_label.cget("text"), "4.5")
        # (4.0 x 3 + 3.0 x 1.5) / 4.5 = 16.5 / 4.5 = 3.666... -> 3.67
        self.assertEqual(self.app.gpa_value_label.cget("text"), "3.67")
        self.assertEqual(self.app.total_points_label.cget("text"), "16.50")

    def test_zero_credit_courses_are_added_but_do_not_change_the_gpa(self) -> None:
        self.add_grade("Calculus", "BA", "4")  # 3.5 x 4 = 14.0
        self.add_score("Physics", "81", "3")  # BB: 3.0 x 3 = 9.0
        self.assertEqual(self.app.gpa_value_label.cget("text"), "3.29")
        self.assertEqual(self.app.total_credits_label.cget("text"), "7")
        self.assertEqual(self.app.total_points_label.cget("text"), "23.00")

        # A 0-credit subject is accepted in both modes, listed, and ignored.
        self.add_grade("Seminar", "AA", "0")
        self.assertEqual(len(self.app.courses), 3)
        self.assertEqual(
            self.app.course_tree.item("2", "values"),
            ("Seminar", "AA", "0", "4.0", "A", "0.00"),
        )
        self.assertEqual(
            self.app.feedback_label.cget("text"),
            "Added! 0 ECTS \u2014 this subject does not affect your GPA.",
        )
        self.assertEqual(self.app.gpa_value_label.cget("text"), "3.29")
        self.assertEqual(self.app.total_credits_label.cget("text"), "7")
        self.assertEqual(self.app.total_points_label.cget("text"), "23.00")

        self.add_score("Workshop", "45", "0")  # FF, but still ignored
        self.assertEqual(
            self.app.course_tree.item("3", "values"),
            ("Workshop", "FF \u00b7 45", "0", "0.0", "F", "0.00"),
        )
        self.assertEqual(self.app.gpa_value_label.cget("text"), "3.29")
        self.assertEqual(self.app.total_credits_label.cget("text"), "7")
        self.assertEqual(self.app.total_points_label.cget("text"), "23.00")
        self.assertEqual(self.app.count_label.cget("text"), "4 subjects")

        # Removing the graded subjects leaves only 0-credit ones: no GPA yet,
        # and adding a graded subject again works normally.
        self.app.course_tree.selection_set(("0", "1"))
        self.app._remove_selected()
        self.assertEqual([c.name for c in self.app.courses], ["Seminar", "Workshop"])
        self.assertEqual(self.app.gpa_value_label.cget("text"), "\u2014")
        self.assertEqual(self.app.total_credits_label.cget("text"), "0")
        self.assertEqual(self.app.total_points_label.cget("text"), "0.00")

        self.add_grade("Calculus", "AA", "2")
        self.assertEqual(self.app.gpa_value_label.cget("text"), "4.00")
        self.assertEqual(self.app.total_credits_label.cget("text"), "2")
        self.assertEqual(self.app.total_points_label.cget("text"), "8.00")

    def test_second_semester_fixture_with_ects_values_gives_3_95(self) -> None:
        for name, grade, ects in (
            ("D201", "AA", "3"),
            ("D202", "AA", "2"),
            ("D203", "BA", "3"),
            ("D204", "AA", "3"),
            ("D205", "AA", "6"),
            ("D206", "AA", "5"),
            ("D207", "AA", "6"),
            ("D208", "AA", "2"),
        ):
            self.add_grade(name, grade, ects)
        self.assertEqual(self.app.total_credits_label.cget("text"), "30")
        self.assertEqual(self.app.total_points_label.cget("text"), "118.50")
        self.assertEqual(self.app.gpa_value_label.cget("text"), "3.95")
        self.assertEqual(
            self.app.course_tree.item("2", "values"),
            ("D203", "BA", "3", "3.5", "B*", "10.50"),
        )

    def test_semester_with_only_zero_credit_courses_shows_no_gpa(self) -> None:
        self.add_grade("Seminar", "AA", "0")
        self.assertEqual(len(self.app.courses), 1)
        self.assertEqual(self.app.course_tree.item("0", "values"),
                         ("Seminar", "AA", "0", "4.0", "A", "0.00"))
        self.assertEqual(self.app.gpa_value_label.cget("text"), "\u2014")
        self.assertEqual(self.app.total_credits_label.cget("text"), "0")
        self.assertEqual(self.app.total_points_label.cget("text"), "0.00")
        self.assertEqual(self.app.count_label.cget("text"), "1 subject")
        self.assertEqual(self.app.empty_label.winfo_manager(), "")
        self.assertEqual(str(self.app.clear_button.cget("state")), "normal")

    def test_bottom_action_buttons_are_visible_without_resizing(self) -> None:
        # Regression: the course table used to claim all the height first and
        # squeeze the action row off the card until the window was resized.
        app = self.app
        app.minsize(1, 1)
        # A withdrawn window keeps stale child sizes, so show it for the test.
        app.deiconify()
        try:
            self._check_bottom_buttons(app)
        finally:
            app.withdraw()

    def _check_bottom_buttons(self, app: GpaCalculatorApp) -> None:
        for geometry in ("1050x800", "1050x640"):
            app.geometry(geometry)
            app.update()
            window_top = app.winfo_rooty()
            window_bottom = window_top + app.winfo_height()
            actions = (app.clear_button, app.remove_button, app.edit_button, app.undo_button)
            for button in actions:
                self.assertEqual(button.winfo_manager(), "pack", geometry)
                top = button.winfo_rooty()
                self.assertGreaterEqual(top, window_top, geometry)
                self.assertLessEqual(top + button.winfo_height(), window_bottom, geometry)
                self.assertGreaterEqual(
                    button.winfo_height(), button.winfo_reqheight(), geometry
                )
            # The course table sits above the card's action buttons.
            self.assertLessEqual(
                app.course_tree.winfo_rooty() + app.course_tree.winfo_height(),
                app.clear_button.winfo_rooty(),
                geometry,
            )
            # The Asian Mode switch now lives in Mr. Papers' own window footer.
            self.assertEqual(app.asian_mode_button.winfo_manager(), "pack", geometry)
            self.assertIs(app.asian_mode_button.master, app.assistant_footer)
            self.assertIs(app.assistant_footer.master, app.assistant_frame)
            self.assertIsNot(app.assistant_footer.master, app)
            # Mr. Papers has his own window and no longer takes course-card space.
            self.assertIsNot(
                app.assistant_frame.master, app.course_tree.master.master
            )


def _relative_luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [
        c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        for c in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_ratio(foreground: str, background: str) -> float:
    lighter, darker = sorted(
        (_relative_luminance(foreground), _relative_luminance(background)),
        reverse=True,
    )
    return (lighter + 0.05) / (darker + 0.05)


class CourseDropdownTests(unittest.TestCase):
    """The Course dropdown in the Add a subject card."""

    def setUp(self) -> None:
        try:
            self.app = GpaCalculatorApp()
        except tk.TclError as exc:  # pragma: no cover - only on display-less systems
            self.skipTest(f"Tkinter display is unavailable: {exc}")
        self.app.withdraw()

    def tearDown(self) -> None:
        if getattr(self, "app", None) is not None:
            try:
                self.app.destroy()
            except tk.TclError:
                pass

    def choice(self, code: str) -> str:
        return next(
            course.choice for course in self.app.course_catalog if course.code == code
        )

    def type_into_course_box(self, text: str) -> None:
        """Simulate typing ``text`` into the course box."""
        self.app.name_var.set(text)
        self.app._on_course_typed(types.SimpleNamespace(keysym="g"))

    def test_course_box_is_an_editable_dropdown_with_every_course(self) -> None:
        app = self.app
        combo = app.course_combo
        self.assertIs(app.name_entry, combo)
        self.assertEqual(combo.winfo_class(), "TCombobox")
        self.assertEqual(str(combo.cget("state")), "normal")
        self.assertEqual(app.course_label.cget("text"), "Course (pick or type)")
        self.assertEqual(
            tuple(combo.cget("values")),
            tuple(course.choice for course in app.course_catalog),
        )
        self.assertEqual(len(app.course_catalog), 624)
        self.assertIn(
            "Pick a course to fill in its ECTS, or type any name yourself",
            [tip.text for tip in app._tooltips],
        )

    def test_picking_a_course_fills_in_its_name_and_ects(self) -> None:
        app = self.app
        app.name_var.set(self.choice("CSE445"))  # what the dropdown inserts
        app._on_course_chosen()
        self.assertEqual(app.name_var.get(), "CSE445 - Introduction to Machine Learning")
        self.assertEqual(app.credits_var.get(), "5")

        # The preview now knows the ECTS that came with the course.
        app.grade_var.set("BA")
        feedback = app.feedback_label.cget("text")
        self.assertIn("Predicted grade: BA", feedback)
        self.assertIn("5 ECTS \u2192 17.50 quality pts", feedback)

        app._add_course()
        self.assertEqual(len(app.courses), 1)
        course = app.courses[0]
        self.assertEqual(course.name, "CSE445 - Introduction to Machine Learning")
        self.assertEqual(course.grade, "BA")
        self.assertEqual(course.credits, 5.0)
        self.assertEqual(app.name_var.get(), "")
        self.assertEqual(app.credits_var.get(), "")
        self.assertEqual(app.total_credits_label.cget("text"), "5")

    def test_typing_filters_the_list_and_a_pick_restores_it(self) -> None:
        app = self.app
        combo = app.course_combo
        all_choices = tuple(combo.cget("values"))

        self.type_into_course_box("machine learning")
        app._on_course_dropdown()
        filtered = tuple(combo.cget("values"))
        self.assertEqual(
            [value.split(" - ")[0] for value in filtered],
            ["AII015", "AII445", "CSE445", "ECC445", "EEE463"],
        )
        self.assertIn("CSE445 - Introduction to Machine Learning (5 ECTS)", filtered)

        # Arrow keys used to move through the list keep the filter in place.
        app._on_course_typed(types.SimpleNamespace(keysym="Down"))
        app._on_course_dropdown()
        self.assertEqual(tuple(combo.cget("values")), filtered)

        # Nothing matches: the list is empty, but manual entry still works.
        self.type_into_course_box("zzzz no such course")
        app._on_course_dropdown()
        self.assertEqual(tuple(combo.cget("values")), ())

        # Picking one resets the filter, so the next open shows every course.
        app.name_var.set(self.choice("CSE445"))
        app._on_course_chosen()
        app._on_course_dropdown()
        self.assertEqual(tuple(combo.cget("values")), all_choices)

    def open_course_list(self) -> None:
        """Show the window, focus the course box and open its list."""
        app = self.app
        app.deiconify()
        app.update()
        app.course_combo.focus_force()
        app.update()
        app.course_combo.event_generate("<Down>")
        app.update()

    def listbox(self) -> str:
        return self.app._course_popdown() + ".f.l"

    def test_open_list_stays_visible_and_filters_live_while_typing(self) -> None:
        app = self.app
        self.open_course_list()
        self.assertTrue(app._course_popdown_visible())
        self.assertEqual(len(app.course_combo.cget("values")), 624)
        # Opening the list keeps keyboard focus in the box, so typing filters
        # it instead of jumping around inside the list.
        self.assertEqual(str(app.tk.call("focus")), str(app.course_combo))

        # A real key press/release inserts "m" and narrows the open list.
        app.course_combo.event_generate("<KeyPress>", keysym="m")
        app.course_combo.event_generate("<KeyRelease>", keysym="m")
        app.update()
        self.assertEqual(app.name_var.get(), "m")
        expected = [c.choice for c in course_catalog_matches(app.course_catalog, "m")]
        self.assertTrue(app._course_popdown_visible())
        self.assertEqual(list(app.course_combo.cget("values")), expected)
        self.assertEqual(int(app.tk.call(self.listbox(), "size")), len(expected))
        self.assertLess(len(expected), 624)

        # Continuing to type keeps the list open and filtered at every step.
        app.name_var.set("machine")
        app._on_course_typed(types.SimpleNamespace(keysym="e"))
        app.update()
        expected = [
            c.choice for c in course_catalog_matches(app.course_catalog, "machine")
        ]
        self.assertTrue(app._course_popdown_visible())
        self.assertEqual(list(app.course_combo.cget("values")), expected)
        self.assertEqual(int(app.tk.call(self.listbox(), "size")), len(expected))
        self.assertEqual(str(app.tk.call("focus")), str(app.course_combo))

        # When nothing matches the list hides; Backspace that makes it match
        # again brings the list straight back without reopening it by hand.
        app.name_var.set("zzzz")
        app._on_course_typed(types.SimpleNamespace(keysym="z"))
        app.update()
        self.assertFalse(app._course_popdown_visible())
        app.name_var.set("z")
        app._on_course_typed(types.SimpleNamespace(keysym="BackSpace"))
        app.update()
        self.assertTrue(app._course_popdown_visible())

        # Escape closes the list (and only the list).
        app.course_combo.event_generate("<Escape>")
        app.update()
        self.assertFalse(app._course_popdown_visible())
        self.assertFalse(app._course_live_filter)

    def test_typing_with_the_list_closed_does_not_open_it_by_itself(self) -> None:
        app = self.app
        app.name_var.set("machine")
        app._on_course_typed(types.SimpleNamespace(keysym="e"))
        app.update()
        self.assertFalse(app._course_popdown_visible())
        self.assertEqual(len(app.course_combo.cget("values")), 624)

        # Down opens the list already filtered by what is in the box.
        self.open_course_list()
        expected = [
            c.choice for c in course_catalog_matches(app.course_catalog, "machine")
        ]
        self.assertTrue(app._course_popdown_visible())
        self.assertEqual(list(app.course_combo.cget("values")), expected)

    def test_arrow_keys_and_enter_pick_the_highlighted_course_in_the_open_list(
        self,
    ) -> None:
        app = self.app
        self.open_course_list()
        app.name_var.set("machine")
        app._on_course_typed(types.SimpleNamespace(keysym="e"))
        app.update()
        choices = list(app.course_combo.cget("values"))
        self.assertGreaterEqual(len(choices), 3)

        app.course_combo.event_generate("<Down>")
        app.update()
        app.course_combo.event_generate("<Down>")
        app.update()
        self.assertEqual(tuple(app.tk.call(self.listbox(), "curselection")), (2,))

        app.course_combo.event_generate("<Up>")
        app.update()
        self.assertEqual(tuple(app.tk.call(self.listbox(), "curselection")), (1,))

        app.course_combo.event_generate("<Return>")
        app.update()
        chosen = find_catalog_course(app.course_catalog, choices[1])
        assert chosen is not None
        self.assertFalse(app._course_popdown_visible())
        self.assertEqual(app.name_var.get(), chosen.subject)
        self.assertEqual(app.credits_var.get(), format_number(chosen.ects, 10))
        self.assertEqual(str(app.tk.call("focus")), str(app.grade_combo))

    def test_opening_an_untouched_or_custom_name_still_shows_all_courses(self) -> None:
        app = self.app
        all_choices = tuple(app.course_combo.cget("values"))
        # A manually typed name is not a filter once the box was not edited
        # since (for example, edit mode fills the box for you).
        app.name_var.set("Research Seminar")
        app._on_course_dropdown()
        self.assertEqual(tuple(app.course_combo.cget("values")), all_choices)

        # Editing an existing manual subject shows the full list too.
        app.grade_var.set("AA")
        app.credits_var.set("2")
        app._add_course()
        app.course_tree.selection_set("0")
        app._start_edit()
        self.assertFalse(app._course_typing)
        app._on_course_dropdown()
        self.assertEqual(tuple(app.course_combo.cget("values")), all_choices)

    def test_a_course_not_in_the_list_is_still_added_by_hand(self) -> None:
        app = self.app
        self.type_into_course_box("Research Seminar")
        app.grade_var.set("AA")
        app.credits_var.set("2")
        app._add_course()
        self.assertEqual(len(app.courses), 1)
        self.assertEqual(app.courses[0].name, "Research Seminar")
        self.assertEqual(app.courses[0].credits, 2.0)

        # A name that only looks like a code is not replaced by a catalog one.
        app.name_var.set("MTH2010")
        app.grade_var.set("BB")
        app.credits_var.set("3")
        app._add_course()
        self.assertEqual(app.courses[1].name, "MTH2010")
        self.assertEqual(app.courses[1].credits, 3.0)

    def test_typing_a_course_code_or_pasting_a_label_fills_it_in_on_add(self) -> None:
        app = self.app
        app.name_var.set("mth201")  # just the code, lower case, no ECTS typed
        app.grade_var.set("BA")
        app._add_course()
        self.assertEqual(len(app.courses), 1)
        first = app.courses[0]
        self.assertEqual(first.name, "MTH201 - Differential Equations")
        self.assertEqual(first.credits, 6.0)

        # A full dropdown label (as if pasted or left in the box) works too.
        app.name_var.set(self.choice("AIE204"))
        app.grade_var.set("AA")
        app._add_course()
        second = app.courses[1]
        self.assertEqual(second.name, "AIE204 - Neural Computation")
        self.assertEqual(second.credits, 4.0)
        self.assertEqual(app.total_credits_label.cget("text"), "10")

    def test_ects_edited_after_picking_the_course_is_kept(self) -> None:
        app = self.app
        app.name_var.set(self.choice("MTH201"))
        app._on_course_chosen()
        self.assertEqual(app.credits_var.get(), "6")
        # The student's programme lists 5 ECTS for this course: they adjust it.
        app.credits_var.set("5")
        app.grade_var.set("BB")
        app._add_course()
        self.assertEqual(app.courses[0].name, "MTH201 - Differential Equations")
        self.assertEqual(app.courses[0].credits, 5.0)

    def test_picking_a_course_while_editing_replaces_name_and_ects_only(self) -> None:
        app = self.app
        app.name_var.set("Old Name")
        app.grade_var.set("BB")
        app.credits_var.set("3")
        app._add_course()
        app.course_tree.selection_set("0")
        app._start_edit()
        self.assertIsNotNone(app._editing_index)

        app.name_var.set(self.choice("ECC206"))
        app._on_course_chosen()
        self.assertEqual(app.name_var.get(), "ECC206 - Statics")
        self.assertEqual(app.credits_var.get(), "7")
        app._add_course()

        self.assertEqual(len(app.courses), 1)
        self.assertEqual(app.courses[0].name, "ECC206 - Statics")
        self.assertEqual(app.courses[0].grade, "BB")
        self.assertEqual(app.courses[0].credits, 7.0)
        self.assertEqual(app.add_button.cget("text"), "Add subject")

    def test_dropdown_degrades_gracefully_without_a_catalog(self) -> None:
        app = self.app
        app.course_catalog = ()
        app._widen_course_dropdown()
        app._on_course_dropdown()
        self.assertEqual(tuple(app.course_combo.cget("values")), ())
        app.name_var.set("Independent Study")
        app.grade_var.set("AA")
        app.credits_var.set("4")
        app._add_course()
        self.assertEqual(app.courses[0].name, "Independent Study")
        self.assertEqual(app.courses[0].credits, 4.0)


class PaletteTests(unittest.TestCase):
    """Checks on the colour palettes that do not need a window."""

    TEXT_PAIRS = (
        ("ink", "card"),
        ("ink", "bg"),
        ("muted", "card"),
        ("muted", "bg"),
        ("accent_text", "card"),
        ("accent_text", "accent_soft"),
        ("danger_text", "card"),
        ("danger_text", "bg"),
        ("ink", "accent_soft"),
        ("ink", "selection_bg"),
        ("header_fg", "header_bg"),
        ("header_muted", "header_bg"),
        ("badge_fg", "badge_bg"),
        ("header_seg_fg", "header_seg_bg"),
        ("header_seg_active_fg", "header_seg_active_bg"),
        ("result_fg", "result_bg"),
        ("result_muted", "result_bg"),
        ("result_bar", "result_bg"),
        ("result_button_fg", "result_button_bg"),
        ("secondary_fg", "secondary_bg"),
        ("danger_fg", "danger_bg"),
        ("ink", "field_bg"),
        ("ink", "field_focus_bg"),
        ("heading_fg", "heading_bg"),
        ("tree_fg", "tree_bg"),
        ("tree_fg", "selection_bg"),
    )

    def test_theme_registry_contains_both_appearances(self) -> None:
        self.assertEqual(THEMES, {THEME_LIGHT: LIGHT_THEME, THEME_DARK: DARK_THEME})
        self.assertEqual(LIGHT_THEME.name, THEME_LIGHT)
        self.assertEqual(DARK_THEME.name, THEME_DARK)

    def test_light_theme_uses_burgundy_on_white(self) -> None:
        self.assertEqual(LIGHT_THEME.accent.lower(), "#8e1b3a")
        self.assertEqual(LIGHT_THEME.header_bg.lower(), "#8e1b3a")
        self.assertEqual(LIGHT_THEME.card.upper(), "#FFFFFF")
        self.assertGreater(
            _relative_luminance(LIGHT_THEME.card),
            _relative_luminance(LIGHT_THEME.bg),
        )

    def test_dark_theme_is_actually_dark(self) -> None:
        self.assertLess(_relative_luminance(DARK_THEME.bg), 0.05)
        self.assertLess(_relative_luminance(DARK_THEME.card), 0.05)
        self.assertGreater(_relative_luminance(DARK_THEME.ink), 0.7)
        self.assertNotEqual(DARK_THEME.accent, LIGHT_THEME.accent)

    def test_every_palette_colour_is_a_six_digit_hex_value(self) -> None:
        for theme in THEMES.values():
            for field in theme.__dataclass_fields__:
                if field == "name":
                    continue
                with self.subTest(theme=theme.name, field=field):
                    value = getattr(theme, field)
                    self.assertRegex(value, r"^#[0-9A-Fa-f]{6}$")

    def test_text_colours_meet_wcag_aa_contrast(self) -> None:
        for theme in THEMES.values():
            for foreground, background in self.TEXT_PAIRS:
                with self.subTest(theme=theme.name, pair=(foreground, background)):
                    self.assertGreaterEqual(
                        _contrast_ratio(
                            getattr(theme, foreground), getattr(theme, background)
                        ),
                        4.5,
                    )
            with self.subTest(theme=theme.name, pair="white on accent"):
                self.assertGreaterEqual(_contrast_ratio("#FFFFFF", theme.accent), 4.5)

    def test_both_themes_define_the_same_tokens(self) -> None:
        self.assertIsInstance(LIGHT_THEME, Theme)
        self.assertEqual(
            set(LIGHT_THEME.__dataclass_fields__),
            set(DARK_THEME.__dataclass_fields__),
        )


class ThemeTests(unittest.TestCase):
    """GUI tests for the light/dark appearance switch."""

    def setUp(self) -> None:
        try:
            self.app = GpaCalculatorApp()
        except tk.TclError as exc:  # pragma: no cover - only on display-less systems
            self.skipTest(f"Tkinter display is unavailable: {exc}")
        self.app.withdraw()

    def tearDown(self) -> None:
        if getattr(self, "app", None) is not None:
            try:
                self.app.destroy()
            except tk.TclError:
                pass

    def assert_color(self, actual: object, expected: str) -> None:
        self.assertEqual(str(actual).lower(), expected.lower())

    def style_color(self, style_name: str, option: str) -> str:
        return str(ttk.Style(self.app).lookup(style_name, option)).lower()

    def add_grade(self, name: str, grade: str, credits: str) -> None:
        if self.app.mode_var.get() != MODE_GRADE:
            self.app.mode_grade_button.invoke()
        self.app.name_var.set(name)
        self.app.grade_var.set(grade)
        self.app.credits_var.set(credits)
        self.app._add_course()

    def test_starts_in_light_theme_with_burgundy_header(self) -> None:
        app, theme = self.app, LIGHT_THEME
        self.assertEqual(app.theme_name, THEME_LIGHT)
        self.assertIs(app.theme, theme)
        self.assertEqual(app.theme_var.get(), THEME_LIGHT)
        self.assert_color(app.cget("bg"), theme.bg)
        self.assert_color(app.feedback_label.cget("fg"), theme.muted)
        self.assert_color(app.feedback_label.cget("bg"), theme.card)
        self.assert_color(app.gpa_value_label.cget("fg"), theme.result_fg)
        self.assert_color(app.gpa_value_label.cget("bg"), theme.result_bg)
        self.assert_color(app.total_credits_label.cget("fg"), theme.result_fg)
        self.assert_color(app.logo_canvas.cget("bg"), theme.header_bg)
        for widget in app._themed_widgets["header_title"]:
            self.assert_color(widget.cget("fg"), theme.header_fg)
            self.assert_color(widget.cget("bg"), theme.header_bg)
        self.assert_color(self.style_color("Accent.TButton", "background"), theme.accent)
        self.assert_color(self.style_color("Treeview", "fieldbackground"), theme.tree_field_bg)

    def test_dark_toggle_repaints_widgets_styles_and_tags(self) -> None:
        app, theme = self.app, DARK_THEME
        app.theme_dark_button.invoke()

        self.assertEqual(app.theme_name, THEME_DARK)
        self.assertIs(app.theme, theme)
        self.assertEqual(app.theme_var.get(), THEME_DARK)
        self.assert_color(app.cget("bg"), theme.bg)
        self.assert_color(app.feedback_label.cget("bg"), theme.card)
        self.assert_color(app.feedback_label.cget("fg"), theme.muted)
        self.assert_color(app.gpa_value_label.cget("fg"), theme.result_fg)
        self.assert_color(app.gpa_value_label.cget("bg"), theme.result_bg)
        self.assert_color(app.total_credits_label.cget("fg"), theme.result_fg)
        self.assert_color(app.logo_canvas.cget("bg"), theme.header_bg)
        for widget in app._themed_widgets["title"]:
            self.assert_color(widget.cget("fg"), theme.ink)
            self.assert_color(widget.cget("bg"), theme.card)
        for widget in app._themed_widgets["result_caption"]:
            self.assert_color(widget.cget("fg"), theme.result_muted)
            self.assert_color(widget.cget("bg"), theme.result_bg)
        for widget in app._themed_widgets["badge"]:
            self.assert_color(widget.cget("bg"), theme.badge_bg)
            self.assert_color(widget.cget("fg"), theme.badge_fg)

        # ttk widgets take their colours from the styles.
        self.assert_color(self.style_color("Accent.TButton", "background"), theme.accent)
        self.assert_color(
            self.style_color("Secondary.TButton", "background"), theme.secondary_bg
        )
        self.assert_color(
            self.style_color("Danger.TButton", "foreground"), theme.danger_fg
        )
        self.assert_color(
            self.style_color("Mode.Toolbutton", "background"), theme.mode_bg
        )
        self.assert_color(
            self.style_color("HeaderSeg.Toolbutton", "background"),
            theme.header_seg_bg,
        )
        self.assert_color(self.style_color("TEntry", "fieldbackground"), theme.field_bg)
        self.assert_color(self.style_color("Treeview", "background"), theme.tree_bg)
        self.assert_color(
            self.style_color("Treeview", "fieldbackground"), theme.tree_field_bg
        )
        self.assert_color(self.style_color("Treeview", "foreground"), theme.tree_fg)
        self.assert_color(
            self.style_color("Treeview.Heading", "background"), theme.heading_bg
        )

        # Row highlights are configured as Treeview tags as well.
        selected_tag = app.course_tree.tag_configure("selected")
        self.assert_color(selected_tag["background"], theme.selection_bg)
        self.assert_color(selected_tag["foreground"], theme.ink)
        highlight_tag = app.scale_tree.tag_configure("highlight")
        self.assert_color(highlight_tag["background"], theme.accent_soft)
        self.assert_color(highlight_tag["foreground"], theme.ink)

    def test_switching_back_to_light_restores_light_colours(self) -> None:
        app, theme = self.app, LIGHT_THEME
        app.theme_dark_button.invoke()
        app.theme_light_button.invoke()

        self.assertEqual(app.theme_name, THEME_LIGHT)
        self.assertEqual(app.theme_var.get(), THEME_LIGHT)
        self.assert_color(app.cget("bg"), theme.bg)
        self.assert_color(self.style_color("Accent.TButton", "background"), theme.accent)
        self.assert_color(app.gpa_value_label.cget("bg"), theme.result_bg)
        self.assert_color(
            app.scale_tree.tag_configure("highlight")["background"], theme.accent_soft
        )

    def test_toggling_theme_keeps_courses_inputs_selection_and_preview(self) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")
        app.mode_score_button.invoke()
        app.name_var.set("Physics")
        app.score_var.set("81")
        app.credits_var.set("3")
        app._add_course()
        app.course_tree.selection_set("0")
        app.update()
        # Leave a live preview and a highlighted scale row on screen.
        app.score_var.set("89")
        self.assertIn("Predicted grade: BA", app.feedback_label.cget("text"))
        self.assertIn("highlight", app.scale_tree.item("BA", "tags"))
        gpa_text = app.gpa_value_label.cget("text")
        feedback_text = app.feedback_label.cget("text")

        app.theme_dark_button.invoke()

        self.assertEqual(app.mode_var.get(), MODE_SCORE)
        self.assertEqual(app.score_var.get(), "89")
        self.assertEqual([c.name for c in app.courses], ["Calculus", "Physics"])
        self.assertEqual(app.course_tree.selection(), ("0",))
        self.assertIn("selected", app.course_tree.item("0", "tags"))
        self.assertEqual(app.gpa_value_label.cget("text"), gpa_text)
        self.assertEqual(app.feedback_label.cget("text"), feedback_text)
        self.assertIn("highlight", app.scale_tree.item("BA", "tags"))
        self.assert_color(
            app.feedback_label.cget("fg"), DARK_THEME.accent_text
        )

        app.theme_light_button.invoke()

        self.assertEqual(app.score_var.get(), "89")
        self.assertEqual([c.name for c in app.courses], ["Calculus", "Physics"])
        self.assertEqual(app.course_tree.selection(), ("0",))
        self.assertIn("highlight", app.scale_tree.item("BA", "tags"))
        self.assert_color(
            app.feedback_label.cget("fg"), LIGHT_THEME.accent_text
        )

    def test_error_feedback_uses_each_theme_danger_colour(self) -> None:
        app = self.app
        app.name_var.set("Physics")
        app.grade_var.set("BB")
        app._add_course()  # credits missing -> validation error

        self.assertTrue(app._feedback_is_error)
        self.assert_color(app.feedback_label.cget("fg"), LIGHT_THEME.danger_text)

        app.theme_dark_button.invoke()
        self.assertTrue(app._feedback_is_error)
        self.assertIn("ECTS value is required.", app.feedback_label.cget("text"))
        self.assert_color(app.feedback_label.cget("fg"), DARK_THEME.danger_text)

        # Fixing the field clears the error and the preview text turns to the
        # accent colour of the active (dark) theme.
        app.credits_var.set("3")
        app.grade_var.set("BB")
        self.assertFalse(app._feedback_is_error)
        self.assert_color(app.feedback_label.cget("fg"), DARK_THEME.accent_text)

    def test_set_theme_validates_names_and_can_be_called_directly(self) -> None:
        app = self.app
        with self.assertRaises(ValueError):
            app.set_theme("midnight")
        self.assertEqual(app.theme_name, THEME_LIGHT)
        self.assertEqual(app.theme_var.get(), THEME_LIGHT)

        app.set_theme(THEME_DARK)
        self.assertEqual(app.theme_name, THEME_DARK)
        self.assert_color(app.cget("bg"), DARK_THEME.bg)

        app.set_theme(THEME_DARK)  # repeating the active theme is harmless
        self.assertEqual(app.theme_name, THEME_DARK)

    def test_window_can_start_in_dark_theme(self) -> None:
        app = GpaCalculatorApp(theme=THEME_DARK)
        app.withdraw()
        try:
            self.assertEqual(app.theme_name, THEME_DARK)
            self.assertEqual(app.theme_var.get(), THEME_DARK)
            self.assert_color(app.cget("bg"), DARK_THEME.bg)
            self.assert_color(app.feedback_label.cget("bg"), DARK_THEME.card)
            self.assert_color(self.style_color_of(app, "Accent.TButton", "background"), DARK_THEME.accent)
        finally:
            app.destroy()

    def test_unknown_starting_theme_falls_back_to_light(self) -> None:
        app = GpaCalculatorApp(theme="midnight")
        app.withdraw()
        try:
            self.assertEqual(app.theme_name, THEME_LIGHT)
            self.assertEqual(app.theme_var.get(), THEME_LIGHT)
        finally:
            app.destroy()

    @staticmethod
    def style_color_of(app: tk.Tk, style_name: str, option: str) -> str:
        return str(ttk.Style(app).lookup(style_name, option)).lower()


class StrictNumberParsingTests(unittest.TestCase):
    def test_comma_decimals_are_accepted(self) -> None:
        self.assertEqual(parse_score("89,5"), 89.5)
        self.assertEqual(parse_credits("3,5"), 3.5)
        self.assertEqual(parse_score(",5"), 0.5)
        self.assertEqual(parse_target_gpa("3,5"), 3.5)
        self.assertEqual(parse_remaining_ects("30,5"), 30.5)

    def test_signed_and_decimal_forms(self) -> None:
        self.assertEqual(parse_score("+85"), 85.0)
        self.assertEqual(parse_score("85.25"), 85.25)
        self.assertEqual(parse_score("0"), 0.0)
        self.assertEqual(parse_credits("-0"), 0.0)

    def test_float_quirks_are_rejected(self) -> None:
        for raw in ("1e2", "1E2", "85e0", "inf", "nan", "0x10", "1_0", "85a", "85.", ".", "85,2,1"):
            with self.subTest(raw=raw):
                with self.assertRaises(InputError) as caught:
                    parse_score(raw)
                self.assertEqual(str(caught.exception), "Predicted score must be a number.")
        for raw in ("1e1", "3_0", "inf", "nan", "3..5"):
            with self.subTest(raw=raw):
                with self.assertRaises(InputError) as caught:
                    parse_credits(raw)
                self.assertEqual(str(caught.exception), "ECTS value must be a number.")


class ScoreTrackingTests(unittest.TestCase):
    def test_score_mode_remembers_entered_score(self) -> None:
        course = create_course("Calculus", "88", "4")
        self.assertEqual(course.score, 88.0)
        self.assertEqual(course.grade_label, "BA \u00b7 88")

    def test_grade_mode_has_no_score(self) -> None:
        course = create_course_from_grade("Calculus", "BA", "4")
        self.assertIsNone(course.score)
        self.assertEqual(course.grade_label, "BA")

    def test_decimal_score_label_has_no_trailing_zeros(self) -> None:
        self.assertEqual(create_course("X", "89.50", "3").grade_label, "BA \u00b7 89.5")
        self.assertEqual(create_course("X", "90.00", "3").grade_label, "AA \u00b7 90")

    def test_course_rejects_invalid_score(self) -> None:
        for bad in (-1, 101, float("nan"), float("inf"), True, "88"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    Course("Test", "BA", 3, bad)  # type: ignore[arg-type]

    def test_score_does_not_change_gpa_maths(self) -> None:
        plain = Course("Calculus", "BA", 4)
        with_score = Course("Calculus", "BA", 4, 88.0)
        self.assertEqual(plain.quality_points, with_score.quality_points)
        self.assertEqual(calculate_gpa([plain]), calculate_gpa([with_score]))


class CumulativeGpaTests(unittest.TestCase):
    def test_readme_cumulative_matches_official_cgpa(self) -> None:
        fall = GpaResult(total_credits=30.0, total_quality_points=115.0, gpa=115.0 / 30.0)
        spring = GpaResult(total_credits=30.0, total_quality_points=118.5, gpa=118.5 / 30.0)
        cgpa = combine_semester_results([fall, spring])
        self.assertIsNotNone(cgpa)
        assert cgpa is not None
        self.assertAlmostEqual(cgpa, 233.5 / 60.0)
        self.assertEqual(f"{cgpa:.2f}", "3.89")

    def test_returns_none_when_there_is_nothing_to_combine(self) -> None:
        self.assertIsNone(combine_semester_results([]))
        self.assertIsNone(combine_semester_results([GpaResult(0.0, 0.0, 0.0)]))

    def test_single_semester_is_its_own_cumulative(self) -> None:
        fall = GpaResult(30.0, 115.0, 115.0 / 30.0)
        self.assertAlmostEqual(combine_semester_results([fall]), 115.0 / 30.0)


class TargetGpaTests(unittest.TestCase):
    """Pure checks for the target-GPA planner helpers."""

    def test_reachable_target_reports_the_needed_average(self) -> None:
        # 3.33 now, target 3.50, 30 ECTS graded and 30 ECTS to come:
        # (3.50 x 60 - 100) / 30 = 3.666...
        plan = plan_target_gpa(3.5, 30.0, 100.0, 30.0)
        self.assertEqual(plan.status, TARGET_REACHABLE)
        self.assertAlmostEqual(plan.required, 110.0 / 30.0)
        self.assertAlmostEqual(plan.total_credits, 60.0)
        self.assertAlmostEqual(plan.max_possible, 220.0 / 60.0)
        self.assertEqual(
            describe_target_plan(plan),
            "Need a 3.67 average in your remaining 30 ECTS to reach 3.50.",
        )

    def test_reachable_target_with_fractional_remaining_ects(self) -> None:
        # (3 x 12.5 - 15) / 7.5 = 3.0
        plan = plan_target_gpa(3.0, 5.0, 15.0, 7.5)
        self.assertEqual(plan.status, TARGET_REACHABLE)
        self.assertAlmostEqual(plan.required, 3.0)
        self.assertIn("remaining 7.5 ECTS", describe_target_plan(plan))

    def test_remaining_only_plan_needs_the_target_average(self) -> None:
        plan = plan_target_gpa(2.5, 0.0, 0.0, 30.0)
        self.assertEqual(plan.status, TARGET_REACHABLE)
        self.assertAlmostEqual(plan.required, 2.5)

    def test_target_already_secured(self) -> None:
        # 3.50 now, target 3.00, only 4 ECTS to come: even straight 0.00s keep
        # the average at 105 / 34 = 3.09, so the needed average is negative.
        plan = plan_target_gpa(3.0, 30.0, 105.0, 4.0)
        self.assertEqual(plan.status, TARGET_SECURED)
        assert plan.required is not None
        self.assertLess(plan.required, 0.0)
        self.assertEqual(
            describe_target_plan(plan),
            "Target 3.00 is already secured \u2014 any grades will do.",
        )

    def test_exactly_zero_needed_average_counts_as_secured(self) -> None:
        # Target 3.00 over 50 ECTS and 150 points already banked:
        # (3.00 x 50 - 150) / 10 = 0.
        plan = plan_target_gpa(3.0, 40.0, 150.0, 10.0)
        self.assertEqual(plan.status, TARGET_SECURED)
        assert plan.required is not None
        self.assertAlmostEqual(plan.required, 0.0)

    def test_average_of_exactly_4_00_is_still_reachable(self) -> None:
        plan = plan_target_gpa(4.0, 30.0, 120.0, 30.0)
        self.assertEqual(plan.status, TARGET_REACHABLE)
        assert plan.required is not None
        self.assertAlmostEqual(plan.required, 4.0)

    def test_target_beyond_4_00_average_is_impossible(self) -> None:
        # 2.00 now over 30 ECTS; straight A's in 30 more give at most 3.00.
        plan = plan_target_gpa(4.0, 30.0, 60.0, 30.0)
        self.assertEqual(plan.status, TARGET_IMPOSSIBLE)
        assert plan.required is not None and plan.max_possible is not None
        self.assertAlmostEqual(plan.required, 6.0)
        self.assertAlmostEqual(plan.max_possible, 3.0)
        self.assertEqual(
            describe_target_plan(plan),
            "Not reachable in 30 ECTS \u2014 best possible is 3.00.",
        )

    def test_impossible_boundary_just_above_4_00(self) -> None:
        plan = plan_target_gpa(4.0, 30.0, 119.9, 30.0)
        self.assertEqual(plan.status, TARGET_IMPOSSIBLE)
        assert plan.max_possible is not None
        self.assertLess(plan.max_possible, 4.0)

    def test_target_achieved_with_no_ects_left(self) -> None:
        plan = plan_target_gpa(3.5, 30.0, 108.0, 0.0)
        self.assertEqual(plan.status, TARGET_ACHIEVED)
        assert plan.current_gpa is not None
        self.assertAlmostEqual(plan.current_gpa, 3.6)
        self.assertEqual(
            describe_target_plan(plan),
            "Target reached \u2014 your average is 3.60.",
        )

    def test_short_of_target_with_no_ects_left(self) -> None:
        plan = plan_target_gpa(3.5, 30.0, 96.0, 0.0)
        self.assertEqual(plan.status, TARGET_NOT_ENOUGH)
        assert plan.current_gpa is not None and plan.gap is not None
        self.assertAlmostEqual(plan.current_gpa, 3.2)
        self.assertAlmostEqual(plan.gap, 0.3)
        self.assertEqual(
            describe_target_plan(plan),
            "You are at 3.20, 0.30 short of 3.50. Enter your remaining ECTS.",
        )

    def test_empty_plan(self) -> None:
        plan = plan_target_gpa(3.0, 0.0, 0.0, 0.0)
        self.assertEqual(plan.status, TARGET_EMPTY)
        self.assertEqual(
            describe_target_plan(plan),
            "Add graded ECTS or remaining ECTS to plan.",
        )
        self.assertEqual(TARGET_HINT_EMPTY, describe_target_plan(plan))

    def test_tile_hero_status_and_sentence_for_every_plan(self) -> None:
        cases = (
            (
                plan_target_gpa(3.5, 30.0, 100.0, 30.0),
                ("3.67", "average needed"),
                "ON TRACK",
                "in your remaining 30 ECTS to reach your 3.50 target.",
            ),
            (
                plan_target_gpa(3.0, 30.0, 105.0, 4.0),
                ("Any grades", "you've already secured it"),
                "SECURED",
                "even the lowest grades in your remaining 4 ECTS "
                "keep you at 3.00 or above.",
            ),
            (
                plan_target_gpa(4.0, 30.0, 60.0, 30.0),
                ("Not reachable", "best possible is 3.00"),
                "OUT OF REACH",
                "even straight A's in your remaining 30 ECTS.",
            ),
            (
                plan_target_gpa(3.5, 30.0, 108.0, 0.0),
                ("Reached", "your average is 3.60"),
                "TARGET MET",
                "You have no ECTS left to grade.",
            ),
            (
                plan_target_gpa(3.5, 30.0, 96.0, 0.0),
                ("0.30 short", "your average is 3.20"),
                "0.30 SHORT",
                "Enter the ECTS you still have to grade to close the gap.",
            ),
            (
                plan_target_gpa(3.0, 0.0, 0.0, 0.0),
                ("No plan yet", ""),
                "",
                TARGET_HINT_EMPTY,
            ),
        )
        for plan, hero, status, tile in cases:
            with self.subTest(status=plan.status):
                self.assertEqual(target_plan_hero(plan), hero)
                self.assertEqual(target_plan_status_label(plan), status)
                self.assertEqual(describe_target_plan_tile(plan), tile)

    def test_rejects_invalid_plan_inputs(self) -> None:
        for bad in (-0.01, 4.01, float("nan"), float("inf")):
            with self.subTest(target=bad):
                with self.assertRaises(ValueError):
                    plan_target_gpa(bad, 30.0, 100.0, 30.0)
        for args in (
            (-1.0, 100.0, 30.0),
            (30.0, -1.0, 30.0),
            (30.0, 100.0, -1.0),
            (float("nan"), 100.0, 30.0),
            (30.0, float("inf"), 30.0),
        ):
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    plan_target_gpa(3.0, *args)
        for bad in (True, "3.0", None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    plan_target_gpa(bad, 30.0, 100.0, 30.0)  # type: ignore[arg-type]

    def test_target_and_remaining_parsers(self) -> None:
        self.assertEqual(parse_target_gpa("3.89"), 3.89)
        self.assertEqual(parse_target_gpa("4"), 4.0)
        self.assertEqual(parse_target_gpa("0"), 0.0)
        self.assertEqual(parse_remaining_ects("0"), 0.0)
        self.assertEqual(parse_remaining_ects(" 45,5 "), 45.5)
        self.assertEqual(parse_remaining_ects("1000"), 1000.0)
        for raw, message in (
            ("", "Target GPA is required."),
            ("abc", "Target GPA must be a number."),
            ("-0.1", "Target GPA must be between 0 and 4."),
            ("4.01", "Target GPA must be between 0 and 4."),
            ("1e1", "Target GPA must be a number."),
        ):
            with self.subTest(raw=raw):
                with self.assertRaises(InputError) as caught:
                    parse_target_gpa(raw)
                self.assertEqual(str(caught.exception), message)
                self.assertEqual(caught.exception.field, "target_gpa")
        for raw, message in (
            ("", "Remaining ECTS is required."),
            ("abc", "Remaining ECTS must be a number."),
            ("-1", "Remaining ECTS cannot be negative."),
            ("1000.1", "Remaining ECTS cannot exceed 1000."),
        ):
            with self.subTest(raw=raw):
                with self.assertRaises(InputError) as caught:
                    parse_remaining_ects(raw)
                self.assertEqual(str(caught.exception), message)
                self.assertEqual(caught.exception.field, "remaining_ects")


class ExportTests(unittest.TestCase):
    def test_summary_lists_courses_totals_and_gpa(self) -> None:
        courses = [
            create_course("Calculus", "88", "4"),
            create_course_from_grade("Physics", "BB", "3"),
        ]
        text = format_summary(courses)
        self.assertIn(
            "1. Calculus \u2014 BA (88% score) \u2014 4 ECTS \u2014 14.00 quality pts",
            text,
        )
        self.assertIn("2. Physics \u2014 BB \u2014 3 ECTS \u2014 9.00 quality pts", text)
        self.assertIn("Total ECTS: 7", text)
        self.assertIn("Quality points: 23.00", text)
        self.assertIn("Predicted GPA: 3.29 / 4.00", text)

    def test_summary_without_credit_courses_reports_no_gpa(self) -> None:
        text = format_summary([Course("Seminar", "AA", 0)])
        self.assertIn("No GPA yet", text)
        self.assertNotIn("Predicted GPA", text)

    def test_csv_has_header_rows_and_totals(self) -> None:
        courses = [
            create_course("Calculus", "88", "4"),
            create_course_from_grade("Physics", "BB", "3"),
        ]
        lines = courses_to_csv(courses).splitlines()
        self.assertEqual(
            lines[0],
            "Subject,Grade,Score,Coefficient,ECTS,ECTS Grade,Quality Points",
        )
        self.assertEqual(lines[1], "Calculus,BA,88,3.5,4,B*,14.00")
        self.assertEqual(lines[2], "Physics,BB,,3.0,3,B*,9.00")
        self.assertEqual(lines[3], "")
        self.assertEqual(lines[4], "Total,,,,7,,23.00")
        self.assertEqual(lines[5], "GPA,,,,,,3.29")

    def test_csv_quotes_commas_in_subject_names(self) -> None:
        csv_text = courses_to_csv([create_course_from_grade("Math, Part 1", "AA", "2")])
        self.assertIn('"Math, Part 1",AA,,4.0,2,A,8.00', csv_text)

    def test_csv_without_credit_courses_has_no_totals(self) -> None:
        csv_text = courses_to_csv([Course("Seminar", "AA", 0)])
        self.assertNotIn("GPA", csv_text)
        self.assertNotIn("Total", csv_text)


class ImportCsvTests(unittest.TestCase):
    def test_csv_round_trip_keeps_subjects_grades_scores_and_ects(self) -> None:
        original = [
            create_course("Calculus", "88", "4"),
            create_course_from_grade("Math, Part 1", "BB", "3"),
            Course("Lab", "NA", 4),
            Course("Seminar", "AA", 0),
        ]
        self.assertEqual(courses_from_csv(courses_to_csv(original)), original)

    def test_score_only_csv_accepts_friendly_headers_and_semicolons(self) -> None:
        text = (
            "\ufeff\r\n"
            "Course;Score (%);ECTS value;Notes\r\n"
            "Physics;88;4;ignored\r\n"
            "\r\n"
            "Chemistry;49,5;3;lower band\r\n"
            "Total;;;;7;;\r\n"
            "GPA;;;;;;3.29\r\n"
        )
        courses = courses_from_csv(text)
        self.assertEqual(
            [(c.name, c.grade, c.score, c.credits) for c in courses],
            [("Physics", "BA", 88.0, 4.0), ("Chemistry", "FF", 49.5, 3.0)],
        )
        # An exported score and grade both survive; the grade wins if they differ.
        edited = courses_from_csv(
            "Subject,Grade,Score,ECTS\nPhysics,AA,88,4\n"
        )
        self.assertEqual(edited[0].grade, "AA")
        self.assertEqual(edited[0].score, 88.0)

    def test_csv_errors_are_clear_and_name_the_row(self) -> None:
        cases = (
            ("", ("empty",)),
            ("Subject,Grade\nMath,AA\n", ("ECTS",)),
            ("Subject,Grade,ECTS\nMath,ZZ,4\n", ("row 2", "grade")),
            ("Subject,Grade,ECTS\nMath,AA,-1\n", ("row 2", "negative")),
            ("Subject,Grade,Score,ECTS\nMath,,,4\n", ("row 2", "grade or score")),
            ("Subject,Grade,ECTS\n,AA,4\n", ("row 2", "subject")),
            ("Subject,Grade,ECTS\nTotal,,7\n", ("no subjects",)),
            (
                "Subject,Grade,ECTS\n"
                + "X" * (MAX_SUBJECT_NAME_LENGTH + 1)
                + ",AA,4\n",
                ("row 2", f"{MAX_SUBJECT_NAME_LENGTH} characters"),
            ),
        )
        for text, expected in cases:
            with self.subTest(text=text[:40]):
                with self.assertRaises(InputError) as caught:
                    courses_from_csv(text)
                message = str(caught.exception).casefold()
                for fragment in expected:
                    self.assertIn(fragment.casefold(), message)

    def test_all_semesters_csv_round_trips_and_is_recognised(self) -> None:
        original = [
            Semester(
                "Fall 2026",
                [
                    create_course("Calculus", "88", "4"),
                    Course("Lab", "NA", 2),
                ],
            ),
            Semester("Spring 2027", [create_course_from_grade("Physics", "BA", "5")]),
            Semester("Empty Term", []),
        ]
        text = semesters_to_csv(original)
        self.assertTrue(text.startswith("Semester,Subject,"))
        self.assertIn("CGPA", text)
        parsed = semesters_from_csv(text)
        self.assertEqual(parsed, original)

        # A single-semester export has no Semester column and is not mistaken
        # for an all-semesters file.
        self.assertIsNone(semesters_from_csv(courses_to_csv(original[0].courses)))

        # Friendly header names and semicolons are accepted too.
        friendly = (
            "Term;Course;Letter Grade;ECTS\n"
            "Fall 2026;Maths;aa;4\n"
            "Fall 2026;Total;;;;4\n"
            "Spring 2027;Physics;BB;5\n"
        )
        parsed_friendly = semesters_from_csv(friendly)
        assert parsed_friendly is not None
        self.assertEqual(
            [(s.name, [c.name for c in s.courses]) for s in parsed_friendly],
            [("Fall 2026", ["Maths"]), ("Spring 2027", ["Physics"])],
        )

    def test_all_semesters_csv_errors_name_the_row(self) -> None:
        cases = (
            ("Semester,Subject,Grade,ECTS\n,Math,AA,4\n", ("row 2", "semester")),
            (
                "Semester,Subject,Grade,ECTS\nFall 2026,Math,ZZ,4\n",
                ("row 2", "grade"),
            ),
            (
                "Semester,Subject,Grade,ECTS\nFall 2026,Total,,4\n",
                ("no subjects",),
            ),
            ("Semester,Subject,Grade,ECTS\n", ("no subjects",)),
            (
                "Semester,Subject,Grade,ECTS\nFall 2026,,,\n",
                ("no subjects",),
            ),
        )
        for text, expected in cases:
            with self.subTest(text=text[:40]):
                with self.assertRaises(InputError) as caught:
                    semesters_from_csv(text)
                message = str(caught.exception).casefold()
                for fragment in expected:
                    self.assertIn(fragment.casefold(), message)

    def test_read_csv_text_handles_excel_encodings_and_delimiters(self) -> None:
        samples = {
            "utf8.csv": (
                "utf-8-sig",
                "Subject,Grade,ECTS\r\nMühendislik,AA,5\r\n",
                ["Mühendislik"],
            ),
            "ansi.csv": (
                "cp1254",
                "Subject,Grade,ECTS\r\nİstatistik,BA,4\r\n",
                ["İstatistik"],
            ),
            "utf16.csv": (
                "utf-16",
                "Subject\tGrade\tECTS\r\nFizik\tBB\t3\r\n",
                ["Fizik"],
            ),
        }
        with tempfile.TemporaryDirectory() as folder:
            for filename, (encoding, body, expected) in samples.items():
                path = os.path.join(folder, filename)
                with open(path, "wb") as handle:
                    handle.write(body.encode(encoding))
                with self.subTest(file=filename):
                    courses = courses_from_csv(read_csv_text(path))
                    self.assertEqual([c.name for c in courses], expected)


class SessionHelperTests(unittest.TestCase):
    def test_default_session_path_is_per_user(self) -> None:
        path = default_session_path()
        self.assertTrue(path.endswith("session.json"))
        self.assertTrue(os.path.isabs(path))

    def test_load_missing_or_invalid_session_returns_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_session(os.path.join(tmp, "missing.json")), {})
            bad = os.path.join(tmp, "bad.json")
            with open(bad, "w", encoding="utf-8") as handle:
                handle.write("{not json")
            self.assertEqual(load_session(bad), {})
            with open(bad, "w", encoding="utf-8") as handle:
                handle.write("[1, 2, 3]")
            self.assertEqual(load_session(bad), {})

    def test_session_courses_round_trip_and_skip_corrupt(self) -> None:
        original = [
            create_course("Calculus", "88", "4"),
            create_course_from_grade("Physics", "BB", "3"),
            Course("Seminar", "AA", 0),
        ]
        raw = [
            {
                "name": course.name,
                "grade": course.grade,
                "credits": course.credits,
                "score": course.score,
            }
            for course in original
        ]
        self.assertEqual(session_courses({"courses": raw}), original)

        dirty = list(raw) + [
            42,
            {"name": "Bad grade", "grade": "ZZ", "credits": 3},
            {"name": "Bad credits", "grade": "AA", "credits": "x"},
            {"name": "Negative", "grade": "AA", "credits": -1},
            {"name": "Bool credits", "grade": "AA", "credits": True},
            {"name": "Bad score", "grade": "AA", "credits": 3, "score": "x"},
        ]
        restored = session_courses({"courses": dirty})
        self.assertEqual(restored[:3], original)
        self.assertEqual(len(restored), 4)
        self.assertEqual(restored[3].name, "Bad score")
        self.assertIsNone(restored[3].score)
        self.assertEqual(session_courses({"courses": "nope"}), [])
        self.assertEqual(session_courses({}), [])


class PolishFeatureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.session_path = os.path.join(self.temp_dir.name, "session.json")
        try:
            self.app = GpaCalculatorApp()
        except tk.TclError as exc:  # pragma: no cover - only on display-less systems
            self.skipTest(f"Tkinter display is unavailable: {exc}")
        self.app.withdraw()

    def tearDown(self) -> None:
        if getattr(self, "app", None) is not None:
            try:
                self.app.destroy()
            except tk.TclError:
                pass
        self.temp_dir.cleanup()

    def add_grade(self, name: str, grade: str, credits: str) -> None:
        if self.app.mode_var.get() != MODE_GRADE:
            self.app.mode_grade_button.invoke()
        self.app.name_var.set(name)
        self.app.grade_var.set(grade)
        self.app.credits_var.set(credits)
        self.app._add_course()

    def add_score(self, name: str, score: str, credits: str) -> None:
        if self.app.mode_var.get() != MODE_SCORE:
            self.app.mode_score_button.invoke()
        self.app.name_var.set(name)
        self.app.score_var.set(score)
        self.app.credits_var.set(credits)
        self.app._add_course()

    # -- live preview -------------------------------------------------------

    def test_preview_shows_quality_points_and_projected_gpa(self) -> None:
        app = self.app
        app.name_var.set("Calculus")
        app.grade_var.set("BA")
        app.credits_var.set("4")
        feedback = app.feedback_label.cget("text")
        self.assertIn("Predicted grade: BA (3.5)", feedback)
        self.assertIn("4 ECTS \u2192 14.00 quality pts", feedback)
        self.assertIn("Projected GPA: 3.50", feedback)

        app._add_course()
        app.grade_var.set("BB")
        app.credits_var.set("3")
        feedback = app.feedback_label.cget("text")
        self.assertIn("3 ECTS \u2192 9.00 quality pts", feedback)
        # (14.0 + 9.0) / (4 + 3) = 3.2857... -> 3.29
        self.assertIn("Projected GPA: 3.29", feedback)

        app.credits_var.set("0")
        feedback = app.feedback_label.cget("text")
        self.assertIn("no GPA change", feedback)
        self.assertNotIn("Projected GPA", feedback)

    def test_preview_accepts_comma_credit_decimals(self) -> None:
        self.app.grade_var.set("AA")
        self.app.credits_var.set("1,5")
        feedback = self.app.feedback_label.cget("text")
        self.assertIn("1.5 ECTS \u2192 6.00 quality pts", feedback)

    # -- edit and undo ------------------------------------------------------

    def test_edit_selected_course_by_button(self) -> None:
        app = self.app
        self.add_score("Physics", "81", "3")  # BB, 9.0 pts
        self.add_grade("Calculus", "BA", "4")  # 14.0 pts
        app.update()
        app.course_tree.selection_set("0")
        app.update()
        self.assertEqual(str(app.edit_button.cget("state")), "normal")

        app.edit_button.invoke()
        self.assertEqual(app.add_button.cget("text"), "Save changes")
        self.assertEqual(app.add_title_label.cget("text"), "Edit subject")
        self.assertEqual(app.cancel_edit_button.winfo_manager(), "pack")
        self.assertEqual(app.mode_var.get(), MODE_SCORE)
        self.assertEqual(app.name_var.get(), "Physics")
        self.assertEqual(app.score_var.get(), "81")
        self.assertEqual(app.credits_var.get(), "3")
        self.assertIn("Editing", app.feedback_label.cget("text"))
        self.assertEqual(str(app.remove_button.cget("state")), "disabled")
        self.assertEqual(str(app.edit_button.cget("state")), "disabled")
        self.assertEqual(str(app.clear_button.cget("state")), "disabled")

        # The preview projects the edited course in place of the old one.
        app.score_var.set("95")
        app.credits_var.set("5")
        feedback = app.feedback_label.cget("text")
        self.assertIn("5 ECTS \u2192 20.00 quality pts", feedback)
        self.assertIn("Updated GPA: 3.78", feedback)  # (20 + 14) / (5 + 4)

        app._add_course()
        self.assertEqual(len(app.courses), 2)
        edited = app.courses[0]
        self.assertEqual(edited.name, "Physics")
        self.assertEqual(edited.grade, "AA")
        self.assertEqual(edited.score, 95.0)
        self.assertEqual(edited.credits, 5.0)
        self.assertEqual(app.courses[1].name, "Calculus")
        self.assertEqual(
            app.course_tree.item("0", "values"),
            ("Physics", "AA \u00b7 95", "5", "4.0", "A", "20.00"),
        )
        self.assertEqual(app.gpa_value_label.cget("text"), "3.78")
        self.assertEqual(app.add_button.cget("text"), "Add subject")
        self.assertEqual(app.add_title_label.cget("text"), "Add a subject")
        self.assertEqual(app.cancel_edit_button.winfo_manager(), "")
        self.assertIn("Updated Physics!", app.feedback_label.cget("text"))
        self.assertEqual(app.name_var.get(), "")
        self.assertEqual(app.score_var.get(), "")
        self.assertEqual(app.credits_var.get(), "")

    def test_edit_grade_mode_course_keeps_original_name_when_blank(self) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")
        app.update()
        app.course_tree.selection_set("0")
        app.update()
        app._start_edit()
        self.assertEqual(app.mode_var.get(), MODE_GRADE)
        self.assertEqual(app.grade_var.get(), "BA")
        app.name_var.set("")
        app.credits_var.set("5")
        app._add_course()
        self.assertEqual(len(app.courses), 1)
        self.assertEqual(app.courses[0].name, "Calculus")
        self.assertEqual(app.courses[0].credits, 5.0)

    def test_cancel_edit_restores_add_mode_without_changing_courses(self) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")
        app.update()
        app.course_tree.selection_set("0")
        app.update()
        app._start_edit()
        app.grade_var.set("AA")
        app.credits_var.set("8")
        app._on_escape_key()
        self.assertEqual([c.grade for c in app.courses], ["BA"])
        self.assertEqual(app.add_button.cget("text"), "Add subject")
        self.assertEqual(app.grade_var.get(), "")
        self.assertEqual(app.credits_var.get(), "")
        self.assertEqual(app.feedback_label.cget("text"), PREVIEW_HINT_GRADE)
        self.assertIsNone(app._editing_index)

    def test_undo_restores_removed_course_in_its_original_position(self) -> None:
        app = self.app
        self.add_grade("A", "AA", "2")
        self.add_grade("B", "BB", "3")
        self.add_grade("C", "CC", "4")
        app.update()
        app.course_tree.selection_set("1")
        app.update()
        app._remove_selected()
        self.assertEqual([c.name for c in app.courses], ["A", "C"])
        self.assertEqual(str(app.undo_button.cget("state")), "normal")
        self.assertIn("Removed removing B", app.feedback_label.cget("text"))

        app.undo_button.invoke()
        self.assertEqual([c.name for c in app.courses], ["A", "B", "C"])
        self.assertEqual(app.course_tree.get_children(), ("0", "1", "2"))
        self.assertEqual(str(app.undo_button.cget("state")), "disabled")
        self.assertIn("Undid removing B", app.feedback_label.cget("text"))

    def test_undo_restores_cleared_and_edited_courses(self) -> None:
        app = self.app
        self.add_grade("A", "AA", "2")
        self.add_grade("B", "BB", "3")
        with patch("gpa_calculator.messagebox.askyesno", return_value=True):
            app._clear_all()
        self.assertEqual(app.courses, [])
        app._undo()
        self.assertEqual([c.name for c in app.courses], ["A", "B"])

        app.update()
        app.course_tree.selection_set("0")
        app.update()
        app._start_edit()
        app.grade_var.set("FF")
        app._add_course()
        self.assertEqual(app.courses[0].grade, "FF")
        app._undo()
        self.assertEqual(app.courses[0].grade, "AA")
        self.assertEqual(app.courses[0].name, "A")

    def test_undo_does_nothing_when_stack_is_empty(self) -> None:
        self.assertEqual(self.app._undo(), "break")
        self.assertEqual(str(self.app.undo_button.cget("state")), "disabled")

    # -- copy / export ------------------------------------------------------

    def test_copy_summary_requires_courses_and_copies_text(self) -> None:
        app = self.app
        app._copy_summary()
        self.assertTrue(app._feedback_is_error)
        self.assertIn("Add at least one subject", app.feedback_label.cget("text"))

        self.add_grade("Calculus", "BA", "4")
        app.update()
        app._copy_summary()
        clipboard = app.clipboard_get()
        self.assertIn(
            "1. Calculus \u2014 BA \u2014 4 ECTS \u2014 14.00 quality pts", clipboard
        )
        self.assertIn("Predicted GPA: 3.50 / 4.00", clipboard)
        self.assertEqual(
            app.feedback_label.cget("text"), "Summary copied to the clipboard."
        )

    def test_export_csv_writes_file_and_reports_cancel(self) -> None:
        app = self.app
        csv_path = os.path.join(self.temp_dir.name, "semester.csv")
        app._export_csv()
        self.assertTrue(app._feedback_is_error)

        self.add_grade("Calculus", "BA", "4")
        with patch(
            "gpa_calculator.filedialog.asksaveasfilename", return_value=csv_path
        ):
            app._export_csv()
        with open(csv_path, "r", encoding="utf-8-sig", newline="") as handle:
            content = handle.read()
        self.assertIn("Subject,Grade,Score,Coefficient,ECTS", content)
        self.assertIn("Calculus,BA,,3.5,4,B*,14.00", content)
        self.assertIn("GPA,,,,,,3.50", content)
        self.assertEqual(
            app.feedback_label.cget("text"), "Exported 1 subject to semester.csv."
        )

        # Cancelling the save dialog leaves everything untouched.
        with patch("gpa_calculator.filedialog.asksaveasfilename", return_value=""):
            app._export_csv()
        self.assertEqual(
            app.feedback_label.cget("text"), "Exported 1 subject to semester.csv."
        )

    def test_import_csv_loads_file_and_can_be_undone(self) -> None:
        app = self.app
        self.assertEqual(app.import_button.cget("text"), "Import CSV")
        csv_path = os.path.join(self.temp_dir.name, "semester.csv")
        courses = [
            create_course("Calculus", "88", "4"),
            create_course_from_grade("Physics", "BB", "3"),
        ]
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as handle:
            handle.write(courses_to_csv(courses))
        with patch(
            "gpa_calculator.filedialog.askopenfilename", return_value=csv_path
        ):
            app._import_csv()
        self.assertEqual(app.courses, courses)
        self.assertEqual(app.course_tree.get_children(), ("0", "1"))
        self.assertEqual(
            app.feedback_label.cget("text"),
            "Imported 2 subjects from semester.csv.",
        )
        self.assertEqual(app._assistant_tip.key, "imported")
        self.assertTrue(app.undo_button.instate(["!disabled"]))
        self.assertEqual(app.total_credits_label.cget("text"), "7")

        # Importing over a non-empty semester asks first, then replaces it.
        single_path = os.path.join(self.temp_dir.name, "one.csv")
        one = [create_course_from_grade("Chemistry", "AA", "5")]
        with open(single_path, "w", encoding="utf-8-sig", newline="") as handle:
            handle.write(courses_to_csv(one))
        with patch(
            "gpa_calculator.filedialog.askopenfilename", return_value=single_path
        ), patch(
            "gpa_calculator.messagebox.askyesno", return_value=True
        ) as ask:
            app._import_csv()
        self.assertEqual(ask.call_count, 1)
        self.assertIn("Replace the 2 subjects", ask.call_args.args[1])
        self.assertEqual(app.courses, one)
        self.assertEqual(
            app.feedback_label.cget("text"),
            "Imported 1 subject from one.csv (replaced 2).",
        )

        # Undo replaces the imported list with the old subjects instead of
        # appending them, and a second undo returns to the empty semester.
        self.assertEqual(app._undo(), "break")
        self.assertEqual(app.courses, courses)
        self.assertIn("Undid importing 1 subject", app.feedback_label.cget("text"))
        self.assertEqual(app._undo(), "break")
        self.assertEqual(app.courses, [])
        self.assertEqual(app.course_tree.get_children(), ())

    def test_import_csv_asks_before_replacing_and_cancels_cleanly(self) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")
        csv_path = os.path.join(self.temp_dir.name, "physics.csv")
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as handle:
            handle.write(
                courses_to_csv([create_course_from_grade("Physics", "AA", "5")])
            )
        with patch(
            "gpa_calculator.filedialog.askopenfilename", return_value=csv_path
        ), patch(
            "gpa_calculator.messagebox.askyesno", return_value=False
        ) as ask:
            app._import_csv()
        self.assertEqual(ask.call_count, 1)
        self.assertEqual([c.name for c in app.courses], ["Calculus"])
        self.assertEqual(
            app.feedback_label.cget("text"),
            "Import cancelled \u2014 nothing was changed.",
        )
        self.assertFalse(app._feedback_is_error)

        # Closing the file picker does nothing and never asks to replace.
        with patch(
            "gpa_calculator.filedialog.askopenfilename", return_value=""
        ) as open_dialog, patch("gpa_calculator.messagebox.askyesno") as ask:
            app._import_csv()
        self.assertEqual(open_dialog.call_count, 1)
        ask.assert_not_called()
        self.assertEqual([c.name for c in app.courses], ["Calculus"])

    def test_import_csv_reports_bad_files_without_changing_courses(self) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")
        bad_path = os.path.join(self.temp_dir.name, "broken.csv")
        with open(bad_path, "w", encoding="utf-8", newline="") as handle:
            handle.write("Subject,Grade,ECTS\nPhysics,ZZ,5\n")
        with patch(
            "gpa_calculator.filedialog.askopenfilename", return_value=bad_path
        ):
            app._import_csv()
        self.assertTrue(app._feedback_is_error)
        message = app.feedback_label.cget("text")
        self.assertIn("Could not import broken.csv", message)
        self.assertIn("Row 2", message)
        self.assertEqual(app._assistant_tip.key, "import_error")
        self.assertEqual([c.name for c in app.courses], ["Calculus"])
        self.assertEqual(str(app.undo_button.cget("state")), "disabled")

        # A file that disappeared before it could be opened is reported too.
        missing = os.path.join(self.temp_dir.name, "missing.csv")
        with patch(
            "gpa_calculator.filedialog.askopenfilename", return_value=missing
        ):
            app._import_csv()
        self.assertTrue(app._feedback_is_error)
        self.assertIn(
            "Could not import missing.csv", app.feedback_label.cget("text")
        )
        self.assertEqual([c.name for c in app.courses], ["Calculus"])

    def test_export_all_and_import_all_semesters_round_trip_with_undo(self) -> None:
        app = self.app
        self.assertEqual(app.export_all_button.cget("text"), "Export all")
        app._export_all_csv()
        self.assertTrue(app._feedback_is_error)
        self.assertIn("Add at least one subject", app.feedback_label.cget("text"))

        self.add_grade("Calculus", "BA", "4")
        app._new_semester()
        self.add_score("Physics", "88", "5")
        app._new_semester()  # an empty 3rd Semester is kept too
        before = [(s.name, list(s.courses)) for s in app.semesters]

        csv_path = os.path.join(self.temp_dir.name, "all.csv")
        with patch(
            "gpa_calculator.filedialog.asksaveasfilename", return_value=csv_path
        ):
            app._export_all_csv()
        with open(csv_path, "r", encoding="utf-8-sig", newline="") as handle:
            content = handle.read()
        self.assertTrue(
            content.startswith("Semester,Subject,Grade,Score,Coefficient,ECTS")
        )
        self.assertIn("CGPA", content)
        self.assertEqual(
            app.feedback_label.cget("text"),
            "Exported 3 semesters (2 subjects) to all.csv.",
        )

        # Importing an Export all file replaces every semester, empties included.
        app._select_semester(0)
        with patch(
            "gpa_calculator.filedialog.askopenfilename", return_value=csv_path
        ), patch(
            "gpa_calculator.messagebox.askyesno", return_value=True
        ) as ask:
            app._import_csv()
        self.assertEqual(ask.call_count, 1)
        self.assertIn("Replace all 3 semesters (2 subjects)", ask.call_args.args[1])
        self.assertEqual([(s.name, list(s.courses)) for s in app.semesters], before)
        self.assertEqual(app.active_semester_index, 0)
        self.assertEqual(
            app.feedback_label.cget("text"),
            "Imported 3 semesters (2 subjects) from all.csv (replaced 3).",
        )

        # Undo puts every earlier semester back, including the active one.
        self.assertEqual(app._undo(), "break")
        self.assertEqual([(s.name, list(s.courses)) for s in app.semesters], before)
        self.assertEqual(
            app.feedback_label.cget("text"), "Undid importing 3 semesters."
        )
        self.assertEqual(str(app.undo_button.cget("state")), "disabled")

        # A file without a Semester column still replaces only the active one.
        single_path = os.path.join(self.temp_dir.name, "single.csv")
        with open(single_path, "w", encoding="utf-8-sig", newline="") as handle:
            handle.write(
                courses_to_csv([create_course_from_grade("Chemistry", "AA", "5")])
            )
        with patch(
            "gpa_calculator.filedialog.askopenfilename", return_value=single_path
        ), patch("gpa_calculator.messagebox.askyesno", return_value=True) as ask:
            app._import_csv()
        self.assertIn("Replace the 1 subject in 1st Semester", ask.call_args.args[1])
        self.assertEqual(len(app.semesters), 3)
        self.assertEqual([c.name for c in app.semesters[0].courses], ["Chemistry"])
        self.assertEqual([c.name for c in app.semesters[1].courses], ["Physics"])
        self.assertEqual(app.semesters[2].courses, [])

    # -- cumulative GPA -----------------------------------------------------

    def test_cumulative_gpa_starts_with_the_second_semester(self) -> None:
        app = self.app
        self.assertEqual(app.cgpa_value_label.cget("text"), "\u2014")
        self.assertEqual(app.cgpa_note_label.cget("text"), CGPA_HINT_NO_SEMESTER)
        self.assertEqual(app.cgpa_caption_label.cget("text"), "CUMULATIVE GPA")

        self.add_grade("Calculus", "AA", "5")  # 20.0 quality points
        self.assertEqual(app.cgpa_value_label.cget("text"), "\u2014")
        self.assertEqual(app.cgpa_note_label.cget("text"), CGPA_HINT_NO_SEMESTER)

        app._new_semester()
        # The new, still-empty semester already shows the running CGPA.
        self.assertEqual(app.cgpa_value_label.cget("text"), "4.00")
        self.assertEqual(
            app.cgpa_note_label.cget("text"), "All 2 semesters \u00b7 5 ECTS"
        )
        self.assertEqual(
            app.semester_summary_label.cget("text"),
            "2 semesters \u00b7 5 ECTS \u00b7 CGPA 4.00",
        )

    def test_two_semesters_without_graded_ects_have_no_cgpa(self) -> None:
        app = self.app
        self.add_grade("Seminar", "AA", "0")
        app._new_semester()
        self.add_grade("Lab", "BB", "0")
        self.assertEqual(app.cgpa_value_label.cget("text"), "\u2014")
        self.assertEqual(app.cgpa_note_label.cget("text"), CGPA_HINT_NO_GRADES)
        self.assertEqual(
            app.semester_summary_label.cget("text"), "2 semesters \u00b7 0 ECTS"
        )

    def test_previous_gpa_and_credits_boxes_are_gone(self) -> None:
        app = self.app
        for attribute in (
            "previous_gpa_entry",
            "previous_credits_entry",
            "previous_gpa_var",
            "previous_credits_var",
        ):
            self.assertFalse(hasattr(app, attribute), attribute)
        result_texts = _collect_texts(app.gpa_value_label.master.master)
        self.assertFalse(
            any("Previous GPA" in text or "Previous credits" in text for text in result_texts)
        )

    def test_ects_disclaimer_is_shown_in_the_add_card_and_grade_scale(self) -> None:
        app = self.app
        self.assertEqual(app.ects_notice_label.cget("text"), ECTS_NOTICE_TEXT)
        add_texts = _collect_texts(app.add_title_label.master)
        self.assertIn("ECTS value", add_texts)
        self.assertIn(ECTS_NOTICE_TEXT, add_texts)
        # The warning sits directly under the Add subject button.
        self.assertEqual(
            int(app.ects_notice_label.grid_info()["row"]),
            int(app.add_button.grid_info()["row"]) + 1,
        )
        self.assertEqual(int(app.ects_notice_label.grid_info()["columnspan"]), 3)
        scale_texts = _collect_texts(app.scale_tab_button.master.master.master)
        self.assertTrue(
            any("never local credit hours" in text for text in scale_texts)
        )

    # -- session persistence ------------------------------------------------

    def test_closing_saves_and_next_launch_restores_everything(self) -> None:
        first = GpaCalculatorApp(session_path=self.session_path)
        try:
            first.withdraw()
            first.mode_score_button.invoke()
            first.name_var.set("Physics")
            first.score_var.set("88")
            first.credits_var.set("4")
            first._add_course()
            first.mode_grade_button.invoke()
            first.name_var.set("Seminar")
            first.grade_var.set("AA")
            first.credits_var.set("0")
            first._add_course()
            first.target_gpa_var.set("3.50")
            first.target_remaining_ects_var.set("30")
            first.theme_dark_button.invoke()
            with patch.object(first, "destroy") as destroyed:
                first._on_close()
                destroyed.assert_called_once()
        finally:
            try:
                first.destroy()
            except tk.TclError:
                pass

        with open(self.session_path, "r", encoding="utf-8") as handle:
            saved = json.load(handle)
        self.assertEqual(saved["theme"], THEME_DARK)
        self.assertEqual(saved["target_gpa"], "3.50")
        self.assertEqual(saved["target_remaining_ects"], "30")
        self.assertNotIn("previous_gpa", saved)
        self.assertNotIn("previous_credits", saved)
        self.assertEqual(len(saved["courses"]), 2)
        self.assertEqual(saved["courses"][0]["score"], 88.0)

        second = GpaCalculatorApp(session_path=self.session_path)
        try:
            second.withdraw()
            self.assertEqual(second.theme_name, THEME_DARK)
            self.assertEqual(
                [course.name for course in second.courses], ["Physics", "Seminar"]
            )
            self.assertEqual(second.courses[0].score, 88.0)
            self.assertEqual(second.courses[0].grade_label, "BA \u00b7 88")
            self.assertEqual(second.courses[1].credits, 0.0)
            self.assertEqual(second.gpa_value_label.cget("text"), "3.50")
            self.assertEqual(second.total_credits_label.cget("text"), "4")
            self.assertEqual(second.target_gpa_var.get(), "3.50")
            self.assertEqual(second.target_remaining_ects_var.get(), "30")
            # The planner values were restored too.
            self.assertEqual(
                second.target_semester_hero_label.cget("text"), "3.50"
            )
            self.assertEqual(
                second.target_semester_hero_caption_label.cget("text"),
                "average needed",
            )
            self.assertEqual(
                second.target_semester_status_label.cget("text"), "ON TRACK"
            )
            self.assertEqual(
                second.target_semester_plan_label.cget("text"),
                "in your remaining 30 ECTS to reach your 3.50 target.",
            )
            self.assertEqual(second.cgpa_value_label.cget("text"), "\u2014")
            self.assertEqual(
                second.cgpa_note_label.cget("text"), CGPA_HINT_NO_SEMESTER
            )
            self.assertEqual(second.course_tree.item("0", "values")[1], "BA \u00b7 88")
        finally:
            second.destroy()

    def test_explicit_theme_wins_over_saved_theme(self) -> None:
        with open(self.session_path, "w", encoding="utf-8") as handle:
            json.dump({"theme": THEME_DARK}, handle)
        app = GpaCalculatorApp(theme=THEME_LIGHT, session_path=self.session_path)
        try:
            app.withdraw()
            self.assertEqual(app.theme_name, THEME_LIGHT)
        finally:
            app.destroy()

    def test_corrupt_session_file_is_ignored(self) -> None:
        with open(self.session_path, "w", encoding="utf-8") as handle:
            handle.write("{broken")
        app = GpaCalculatorApp(session_path=self.session_path)
        try:
            app.withdraw()
            self.assertEqual(app.theme_name, THEME_LIGHT)
            self.assertEqual(app.courses, [])
            self.assertEqual(app.gpa_value_label.cget("text"), "\u2014")
        finally:
            app.destroy()

    def test_px_helper_scales_measurements(self) -> None:
        app = self.app
        self.assertGreaterEqual(app.scale_factor, 1.0)
        self.assertEqual(app.px(10), round(10 * app.scale_factor))
        self.assertGreaterEqual(app.px(10), 10)


def _collect_texts(widget: tk.Misc) -> list[str]:
    """Every -text option in a widget subtree (labels, buttons, radios)."""
    texts: list[str] = []
    for child in widget.winfo_children():
        try:
            text = child.cget("text")
        except tk.TclError:
            text = None
        if text:
            texts.append(str(text))
        texts.extend(_collect_texts(child))
    return texts


def _all_widgets(widget: tk.Misc) -> list[tk.Misc]:
    """Every descendant of a widget, including the widget itself."""
    found: list[tk.Misc] = [widget]
    for child in widget.winfo_children():
        found.extend(_all_widgets(child))
    return found


class SemesterHelperTests(unittest.TestCase):
    def test_default_semester_names_use_correct_ordinals(self) -> None:
        cases = (
            (1, "1st Semester"),
            (2, "2nd Semester"),
            (3, "3rd Semester"),
            (4, "4th Semester"),
            (11, "11th Semester"),
            (12, "12th Semester"),
            (13, "13th Semester"),
            (21, "21st Semester"),
            (22, "22nd Semester"),
            (23, "23rd Semester"),
            (101, "101st Semester"),
            (111, "111th Semester"),
        )
        for number, expected in cases:
            with self.subTest(number=number):
                self.assertEqual(default_semester_name(number), expected)
        for bad in (0, -1, True, 1.5, "1"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    default_semester_name(bad)  # type: ignore[arg-type]

    def test_next_default_semester_name_skips_existing_names(self) -> None:
        self.assertEqual(next_default_semester_name([]), "1st Semester")
        self.assertEqual(next_default_semester_name(["1st Semester"]), "2nd Semester")
        self.assertEqual(next_default_semester_name(["Fall 2026"]), "2nd Semester")
        self.assertEqual(
            next_default_semester_name(["1st Semester", "3rd Semester"]),
            "4th Semester",
        )
        self.assertEqual(
            next_default_semester_name(["2nd Semester", "Fall 2026"]),
            "3rd Semester",
        )
        self.assertEqual(
            next_default_semester_name(["1st Semester", "2nd Semester", "Fall 2026"]),
            "3rd Semester",
        )

    def test_normalise_semester_name(self) -> None:
        self.assertEqual(normalise_semester_name("  Fall   2026 "), "Fall 2026")
        self.assertEqual(normalise_semester_name("", "2nd Semester"), "2nd Semester")
        self.assertEqual(
            normalise_semester_name("   ", "  "), DEFAULT_FIRST_SEMESTER_NAME
        )
        self.assertEqual(
            normalise_semester_name("x" * MAX_SEMESTER_NAME_LENGTH),
            "x" * MAX_SEMESTER_NAME_LENGTH,
        )
        with self.assertRaises(InputError) as caught:
            normalise_semester_name("x" * (MAX_SEMESTER_NAME_LENGTH + 1))
        self.assertIn("40 characters or fewer", str(caught.exception))

    def test_semester_dataclass_normalises_names(self) -> None:
        semester = Semester("  Spring   2027 ", [Course("Calculus", "BA", 4)])
        self.assertEqual(semester.name, "Spring 2027")
        self.assertEqual(len(semester.courses), 1)
        self.assertEqual(Semester("   ").name, DEFAULT_FIRST_SEMESTER_NAME)
        self.assertEqual(Semester("Fall").courses, [])


class CombineSemesterResultsTests(unittest.TestCase):
    def test_two_semesters_match_the_official_cumulative(self) -> None:
        fall = GpaResult(30.0, 115.0, 115.0 / 30.0)
        spring = GpaResult(30.0, 118.5, 118.5 / 30.0)
        combined = combine_semester_results([fall, spring])
        self.assertIsNotNone(combined)
        assert combined is not None
        self.assertAlmostEqual(combined, 233.5 / 60.0)
        self.assertEqual(f"{combined:.2f}", "3.89")

    def test_three_semesters_add_up_points_and_ects(self) -> None:
        results = [
            GpaResult(5.0, 20.0, 4.0),
            GpaResult(5.0, 15.0, 3.0),
            GpaResult(10.0, 30.0, 3.0),
        ]
        self.assertEqual(combine_semester_results(results), 65.0 / 20.0)

    def test_returns_none_when_there_are_no_credits(self) -> None:
        self.assertIsNone(combine_semester_results([]))
        self.assertIsNone(combine_semester_results([GpaResult(0.0, 0.0, 0.0)]))
        self.assertIsNone(
            combine_semester_results([GpaResult(0.0, 0.0, 0.0), GpaResult(0.0, 0.0, 0.0)])
        )


class SemesterSessionTests(unittest.TestCase):
    def test_semesters_round_trip_including_scores(self) -> None:
        original = [
            Semester(
                "Fall 2026",
                [create_course("Calculus", "88", "4"), Course("Seminar", "AA", 0)],
            ),
            Semester("Spring 2027", [create_course_from_grade("Physics", "BB", "3")]),
        ]
        data = {"semesters": [semester_to_session_dict(s) for s in original]}
        restored = session_semesters(data)
        self.assertEqual([s.name for s in restored], ["Fall 2026", "Spring 2027"])
        self.assertEqual([s.courses for s in restored], [s.courses for s in original])
        self.assertEqual(restored[0].courses[0].score, 88.0)
        self.assertIsNone(restored[1].courses[0].score)
        self.assertEqual(session_semesters({}), [Semester(DEFAULT_FIRST_SEMESTER_NAME)])

    def test_legacy_session_with_only_courses_becomes_first_semester(self) -> None:
        course = create_course_from_grade("Calculus", "BA", "4")
        legacy = {
            "version": 1,
            "courses": [
                {"name": course.name, "grade": course.grade, "credits": course.credits}
            ],
        }
        self.assertEqual(
            session_semesters(legacy), [Semester("1st Semester", [course])]
        )

    def test_corrupt_semester_entries_are_skipped(self) -> None:
        good = create_course_from_grade("Physics", "BB", "3")
        data = {
            "semesters": [
                42,
                {
                    "name": "Fall 2026",
                    "courses": [{"name": "Physics", "grade": "BB", "credits": 3}],
                },
                "nope",
                {"name": "Broken courses", "courses": "not a list"},
                {
                    "name": "Only bad courses",
                    "courses": [{"grade": "ZZ", "credits": 3}],
                },
            ]
        }
        restored = session_semesters(data)
        self.assertEqual(
            [s.name for s in restored],
            ["Fall 2026", "Broken courses", "Only bad courses"],
        )
        self.assertEqual(restored[0].courses, [good])
        self.assertEqual(restored[1].courses, [])
        self.assertEqual(restored[2].courses, [])

    def test_overlong_saved_name_is_trimmed_and_empty_name_gets_default(self) -> None:
        restored = session_semesters(
            {
                "semesters": [
                    {"name": "N" * 80, "courses": []},
                    {"name": "   ", "courses": []},
                ]
            }
        )
        self.assertEqual(len(restored), 2)
        self.assertEqual(len(restored[0].name), MAX_SEMESTER_NAME_LENGTH)
        self.assertEqual(restored[1].name, "2nd Semester")

    def test_non_list_semesters_fall_back_to_top_level_courses(self) -> None:
        course = Course("Calculus", "BA", 4)
        data = {
            "semesters": "not a list",
            "courses": [{"name": "Calculus", "grade": "BA", "credits": 4}],
        }
        self.assertEqual(
            session_semesters(data), [Semester("1st Semester", [course])]
        )
        self.assertEqual(
            session_semesters({"semesters": [], "courses": []}),
            [Semester("1st Semester")],
        )


class SemesterUiTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.app = GpaCalculatorApp()
        except tk.TclError as exc:  # pragma: no cover - only on display-less systems
            self.skipTest(f"Tkinter display is unavailable: {exc}")
        self.app.withdraw()

    def tearDown(self) -> None:
        if getattr(self, "app", None) is not None:
            try:
                self.app.destroy()
            except tk.TclError:
                pass

    def add_grade(self, name: str, grade: str, credits: str) -> None:
        if self.app.mode_var.get() != MODE_GRADE:
            self.app.mode_grade_button.invoke()
        self.app.name_var.set(name)
        self.app.grade_var.set(grade)
        self.app.credits_var.set(credits)
        self.app._add_course()

    def test_initial_semester_toolbar_state(self) -> None:
        app = self.app
        self.assertEqual(tuple(app.semester_combo.cget("values")), ("1st Semester",))
        self.assertEqual(app.semester_combo.current(), 0)
        self.assertEqual(app.semester_var.get(), "1st Semester")
        self.assertEqual(str(app.prev_semester_button.cget("state")), "disabled")
        self.assertEqual(str(app.next_semester_button.cget("state")), "disabled")
        self.assertEqual(str(app.delete_semester_button.cget("state")), "disabled")
        self.assertEqual(str(app.new_semester_button.cget("state")), "normal")
        self.assertEqual(str(app.rename_semester_button.cget("state")), "normal")
        self.assertEqual(str(app.semester_combo.cget("state")), "readonly")
        self.assertEqual(
            app.semester_summary_label.cget("text"), "1 semester \u00b7 0 ECTS"
        )

    def test_new_semester_keeps_previous_and_starts_empty_with_auto_cgpa(self) -> None:
        app = self.app
        self.add_grade("Calculus", "AA", "5")  # 20.00 pts, 4.00 GPA
        app._new_semester()
        self.assertEqual([s.name for s in app.semesters], ["1st Semester", "2nd Semester"])
        self.assertEqual(app.active_semester_index, 1)
        self.assertEqual(app.semester_var.get(), "2nd Semester")
        self.assertEqual(app.semester_combo.current(), 1)
        self.assertEqual(tuple(app.semester_combo.cget("values")), ("1st Semester", "2nd Semester"))
        self.assertEqual(app.courses, [])
        self.assertEqual(app.course_tree.get_children(), ())
        self.assertEqual(app.gpa_value_label.cget("text"), "\u2014")
        self.assertEqual(app.count_label.cget("text"), "0 subjects")
        self.assertEqual(str(app.prev_semester_button.cget("state")), "normal")
        self.assertEqual(str(app.next_semester_button.cget("state")), "disabled")
        self.assertEqual(str(app.delete_semester_button.cget("state")), "normal")
        self.assertIn("Started 2nd Semester", app.feedback_label.cget("text"))
        # The new, still-empty semester already shows the running CGPA.
        self.assertEqual(app.cgpa_value_label.cget("text"), "4.00")
        self.assertEqual(app.cgpa_note_label.cget("text"), "All 2 semesters \u00b7 5 ECTS")
        self.assertEqual(app.semester_summary_label.cget("text"), "2 semesters \u00b7 5 ECTS \u00b7 CGPA 4.00")

        self.add_grade("Physics", "BB", "5")  # 15.00 pts, 3.00 GPA
        self.assertEqual(app.gpa_value_label.cget("text"), "3.00")
        self.assertEqual(app.total_credits_label.cget("text"), "5")
        # (20 + 15) / (5 + 5) = 3.50
        self.assertEqual(app.cgpa_value_label.cget("text"), "3.50")
        self.assertEqual(app.cgpa_note_label.cget("text"), "All 2 semesters \u00b7 10 ECTS")
        self.assertEqual(app.semester_summary_label.cget("text"), "2 semesters \u00b7 10 ECTS \u00b7 CGPA 3.50")
        self.assertEqual([c.name for c in app.semesters[0].courses], ["Calculus"])
        self.assertEqual([c.name for c in app.semesters[1].courses], ["Physics"])

    def test_new_semester_requires_a_subject_in_the_current_one(self) -> None:
        app = self.app
        app._new_semester()
        self.assertEqual(len(app.semesters), 1)
        self.assertTrue(app._feedback_is_error)
        self.assertIn("Add a subject to 1st Semester first", app.feedback_label.cget("text"))

        self.add_grade("Calculus", "BA", "4")
        app._new_semester()
        self.assertEqual(len(app.semesters), 2)
        self.assertFalse(app._feedback_is_error)
        app._new_semester()  # the brand-new 2nd Semester is empty
        self.assertEqual(len(app.semesters), 2)
        self.assertTrue(app._feedback_is_error)
        self.assertIn("Add a subject to 2nd Semester first", app.feedback_label.cget("text"))

    def test_switching_semesters_restores_table_and_clears_the_form(self) -> None:
        app = self.app
        self.add_grade("Calculus", "AA", "5")
        app._new_semester()
        self.add_grade("Physics", "BB", "5")
        app.name_var.set("Draft")
        app.grade_var.set("CC")
        app.credits_var.set("2")

        app.semester_combo.current(0)
        app._on_semester_selected()
        self.assertEqual(app.active_semester_index, 0)
        self.assertEqual(app.semester_var.get(), "1st Semester")
        self.assertEqual(app.semester_combo.current(), 0)
        self.assertEqual([c.name for c in app.courses], ["Calculus"])
        self.assertEqual(app.course_tree.item("0", "values")[0], "Calculus")
        self.assertEqual(app.gpa_value_label.cget("text"), "4.00")
        self.assertEqual(app.total_credits_label.cget("text"), "5")
        self.assertEqual(app.count_label.cget("text"), "1 subject")
        self.assertEqual(app.name_var.get(), "")
        self.assertEqual(app.grade_var.get(), "")
        self.assertEqual(app.credits_var.get(), "")
        self.assertEqual(app.feedback_label.cget("text"), PREVIEW_HINT_GRADE)
        self.assertEqual(str(app.prev_semester_button.cget("state")), "disabled")
        self.assertEqual(str(app.next_semester_button.cget("state")), "normal")
        self.assertEqual(app.cgpa_value_label.cget("text"), "3.50")

        app._next_semester()
        self.assertEqual(app.active_semester_index, 1)
        self.assertEqual(app.semester_var.get(), "2nd Semester")
        self.assertEqual([c.name for c in app.courses], ["Physics"])
        self.assertEqual(app.gpa_value_label.cget("text"), "3.00")
        self.assertEqual(str(app.prev_semester_button.cget("state")), "normal")
        self.assertEqual(str(app.next_semester_button.cget("state")), "disabled")

        app._previous_semester()
        self.assertEqual(app.active_semester_index, 0)

        # Out-of-range requests are ignored and the toolbar stays in sync.
        app._select_semester(9)
        self.assertEqual(app.active_semester_index, 0)
        self.assertEqual(app.semester_var.get(), "1st Semester")
        app._previous_semester()
        self.assertEqual(app.active_semester_index, 0)

    def test_switching_semester_clears_the_undo_stack(self) -> None:
        app = self.app
        self.add_grade("A", "AA", "2")
        self.add_grade("B", "BB", "2")
        app.update()
        app.course_tree.selection_set("0")
        app.update()
        app._remove_selected()
        self.assertEqual(str(app.undo_button.cget("state")), "normal")
        app._new_semester()
        self.assertEqual(str(app.undo_button.cget("state")), "disabled")
        self.assertEqual(app._undo(), "break")
        self.assertEqual([c.name for c in app.semesters[0].courses], ["B"])

    def test_rename_semester_and_next_default_name(self) -> None:
        app = self.app
        self.add_grade("Calculus", "AA", "5")
        with patch("gpa_calculator.simpledialog.askstring", return_value="Fall 2026"):
            app._rename_semester()
        self.assertEqual(app.semesters[0].name, "Fall 2026")
        self.assertEqual(app.semester_var.get(), "Fall 2026")
        self.assertEqual(tuple(app.semester_combo.cget("values")), ("Fall 2026",))
        self.assertEqual(app.feedback_label.cget("text"), "Renamed semester to Fall 2026.")

        app._new_semester()
        self.assertEqual([s.name for s in app.semesters], ["Fall 2026", "2nd Semester"])
        self.assertEqual(app.semester_var.get(), "2nd Semester")

    def test_rename_semester_validates_input(self) -> None:
        app = self.app
        self.add_grade("Calculus", "AA", "5")

        with patch("gpa_calculator.simpledialog.askstring", return_value=None):
            app._rename_semester()
        self.assertEqual(app.semesters[0].name, "1st Semester")

        with patch("gpa_calculator.simpledialog.askstring", return_value="   "):
            app._rename_semester()
        self.assertTrue(app._feedback_is_error)
        self.assertEqual(app.feedback_label.cget("text"), "Semester name cannot be empty.")
        self.assertEqual(app.semesters[0].name, "1st Semester")

        long_name = "x" * (MAX_SEMESTER_NAME_LENGTH + 1)
        with patch("gpa_calculator.simpledialog.askstring", return_value=long_name):
            app._rename_semester()
        self.assertTrue(app._feedback_is_error)
        self.assertIn("40 characters or fewer", app.feedback_label.cget("text"))
        self.assertEqual(app.semesters[0].name, "1st Semester")

        with patch(
            "gpa_calculator.simpledialog.askstring", return_value="  Spring   2027 "
        ):
            app._rename_semester()
        self.assertEqual(app.semesters[0].name, "Spring 2027")
        self.assertEqual(app.semester_var.get(), "Spring 2027")
        self.assertEqual(str(app.semester_combo.cget("values")), "('Spring 2027',)")

        app._new_semester()
        self.assertEqual(app.semesters[1].name, "2nd Semester")
        with patch(
            "gpa_calculator.simpledialog.askstring", return_value="spring 2027"
        ):
            app._rename_semester()
        self.assertTrue(app._feedback_is_error)
        self.assertIn("already called", app.feedback_label.cget("text"))
        self.assertEqual(app.semesters[1].name, "2nd Semester")

    def test_delete_semester_confirms_and_clamps_active_index(self) -> None:
        app = self.app
        self.add_grade("A", "AA", "2")
        app._new_semester()
        self.add_grade("B", "BB", "3")

        with patch("gpa_calculator.messagebox.askyesno", return_value=False) as ask:
            app._delete_semester()
        ask.assert_called_once()
        self.assertIn("2nd Semester", ask.call_args.args[1])
        self.assertIn("1 subject", ask.call_args.args[1])
        self.assertEqual(len(app.semesters), 2)

        with patch("gpa_calculator.messagebox.askyesno", return_value=True) as ask:
            app._delete_semester()
        self.assertEqual(len(app.semesters), 1)
        self.assertEqual(app.semesters[0].name, "1st Semester")
        self.assertEqual(app.active_semester_index, 0)
        self.assertEqual(app.semester_var.get(), "1st Semester")
        self.assertEqual(app.semester_combo.current(), 0)
        self.assertEqual([c.name for c in app.courses], ["A"])
        self.assertEqual(app.gpa_value_label.cget("text"), "4.00")
        self.assertEqual(str(app.delete_semester_button.cget("state")), "disabled")
        self.assertEqual(str(app.prev_semester_button.cget("state")), "disabled")
        self.assertEqual(app.cgpa_value_label.cget("text"), "\u2014")
        self.assertEqual(app.feedback_label.cget("text"), "Deleted 2nd Semester.")

        # Deleting a middle semester keeps a sensible active index.
        app._new_semester()
        self.add_grade("B", "BB", "3")
        app._new_semester()
        self.add_grade("C", "CC", "4")
        app._select_semester(1)
        with patch("gpa_calculator.messagebox.askyesno", return_value=True):
            app._delete_semester()
        self.assertEqual([s.name for s in app.semesters], ["1st Semester", "3rd Semester"])
        self.assertEqual(app.active_semester_index, 1)
        self.assertEqual(app.semester_var.get(), "3rd Semester")
        self.assertEqual([c.name for c in app.courses], ["C"])
        self.assertEqual(tuple(app.semester_combo.cget("values")), ("1st Semester", "3rd Semester"))

    def test_delete_semester_with_only_one_is_a_no_op(self) -> None:
        app = self.app
        self.add_grade("A", "AA", "2")
        with patch("gpa_calculator.messagebox.askyesno") as ask:
            app._delete_semester()
        ask.assert_not_called()
        self.assertEqual(len(app.semesters), 1)
        self.assertEqual([c.name for c in app.courses], ["A"])

    def test_cgpa_combines_all_saved_semesters_automatically(self) -> None:
        app = self.app
        self.add_grade("A", "AA", "5")  # 20.00 pts
        app._new_semester()
        self.add_grade("B", "BB", "5")  # 15.00 pts
        self.assertEqual(app.cgpa_value_label.cget("text"), "3.50")
        self.assertEqual(app.cgpa_note_label.cget("text"), "All 2 semesters \u00b7 10 ECTS")
        self.assertEqual(app.semester_summary_label.cget("text"), "2 semesters \u00b7 10 ECTS \u00b7 CGPA 3.50")

        # A third semester joins the same pool of points and ECTS.
        app._new_semester()
        self.add_grade("C", "CC", "5")  # 10.00 pts
        # (20 + 15 + 10) / 15 = 3.00
        self.assertEqual(app.cgpa_value_label.cget("text"), "3.00")
        self.assertEqual(app.cgpa_note_label.cget("text"), "All 3 semesters \u00b7 15 ECTS")
        self.assertEqual(app.semester_summary_label.cget("text"), "3 semesters \u00b7 15 ECTS \u00b7 CGPA 3.00")

        # Removing the active semester's grades falls back to the others.
        with patch("gpa_calculator.messagebox.askyesno", return_value=True):
            app._clear_all()
        self.assertEqual(app.cgpa_value_label.cget("text"), "3.50")
        self.assertEqual(app.cgpa_note_label.cget("text"), "All 3 semesters \u00b7 10 ECTS")
        self.assertEqual(app.semester_summary_label.cget("text"), "3 semesters \u00b7 10 ECTS \u00b7 CGPA 3.50")

    def test_zero_credit_semester_is_left_out_of_the_cgpa(self) -> None:
        app = self.app
        self.add_grade("Seminar", "AA", "0")  # no credits: no result yet
        app._new_semester()
        self.add_grade("Calculus", "AA", "5")
        self.assertEqual(app.cgpa_value_label.cget("text"), "4.00")
        self.assertEqual(app.cgpa_note_label.cget("text"), "All 2 semesters \u00b7 5 ECTS")
        self.assertEqual(app.semester_summary_label.cget("text"), "2 semesters \u00b7 5 ECTS \u00b7 CGPA 4.00")

    def test_editing_disables_semester_controls_until_cancelled(self) -> None:
        app = self.app
        self.add_grade("A", "AA", "2")
        app._new_semester()
        self.add_grade("B", "BB", "3")
        app.update()
        app.course_tree.selection_set("0")
        app.update()
        self.assertEqual(str(app.delete_semester_button.cget("state")), "normal")

        app._start_edit()
        self.assertEqual(str(app.delete_semester_button.cget("state")), "disabled")
        self.assertEqual(str(app.new_semester_button.cget("state")), "disabled")
        self.assertEqual(str(app.rename_semester_button.cget("state")), "disabled")
        self.assertEqual(str(app.prev_semester_button.cget("state")), "disabled")
        self.assertEqual(str(app.next_semester_button.cget("state")), "disabled")
        self.assertEqual(str(app.semester_combo.cget("state")), "disabled")
        # Semester actions are ignored while an edit is in progress.
        app._new_semester()
        app._rename_semester()
        app._delete_semester()
        self.assertEqual(len(app.semesters), 2)
        self.assertEqual(app._editing_index, 0)

        app._cancel_edit()
        self.assertEqual(str(app.semester_combo.cget("state")), "readonly")
        self.assertEqual(str(app.delete_semester_button.cget("state")), "normal")
        self.assertEqual(str(app.new_semester_button.cget("state")), "normal")
        self.assertEqual(str(app.rename_semester_button.cget("state")), "normal")
        self.assertEqual(str(app.prev_semester_button.cget("state")), "normal")
        self.assertEqual(str(app.next_semester_button.cget("state")), "disabled")

    def test_copy_summary_appends_the_cumulative_gpa(self) -> None:
        app = self.app
        self.add_grade("A", "AA", "5")
        app._new_semester()
        self.add_grade("B", "BB", "5")
        app._copy_summary()
        clipboard = app.clipboard_get()
        self.assertIn("Predicted GPA: 3.00 / 4.00", clipboard)
        self.assertIn("Cumulative GPA: 3.50 / 4.00", clipboard)

    def test_export_suggests_a_filename_from_the_semester_name(self) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")
        with patch("gpa_calculator.simpledialog.askstring", return_value="Fall 2026"):
            app._rename_semester()
        with patch(
            "gpa_calculator.filedialog.asksaveasfilename", return_value=""
        ) as save:
            app._export_csv()
        self.assertEqual(save.call_args.kwargs["initialfile"], "Fall_2026_gpa.csv")
        self.assertEqual(save.call_args.kwargs["title"], "Export Fall 2026 as CSV")


class WelcomeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.session_path = os.path.join(self.temp_dir.name, "session.json")
        self._apps: list[GpaCalculatorApp] = []
        try:
            self.app = self._make_app()
        except tk.TclError as exc:  # pragma: no cover - only on display-less systems
            self.temp_dir.cleanup()
            self.skipTest(f"Tkinter display is unavailable: {exc}")

    def _make_app(self, **kwargs: object) -> GpaCalculatorApp:
        app = GpaCalculatorApp(session_path=self.session_path, **kwargs)
        app.withdraw()
        self._apps.append(app)
        return app

    def tearDown(self) -> None:
        for app in getattr(self, "_apps", []):
            try:
                app.destroy()
            except tk.TclError:
                pass
        self.temp_dir.cleanup()

    def test_first_launch_shows_welcome_with_explanation_and_starter_preview(self) -> None:
        app = self.app
        self.assertTrue(app._welcome_visible)
        self.assertFalse(app._onboarded)
        self.assertEqual(app.welcome_frame.winfo_manager(), "place")
        self.assertEqual(app.welcome_start_button.cget("text"), "Start with my 1st Semester")
        self.assertEqual(app.semester_var.get(), "1st Semester")
        self.assertEqual(app.courses, [])
        texts = _collect_texts(app.welcome_frame)
        self.assertIn("Start your first semester\nwith confidence.", texts)
        self.assertIn("STARTER PREVIEW", texts)
        self.assertTrue(any("CUMULATIVE GPA" in text for text in texts))
        self.assertIn("REMEMBERED SEMESTERS", texts)
        self.assertIn("Add your subjects", texts)
        self.assertIn("Developed by Papers", texts)
        self.assertEqual(APP_AUTHOR, "Papers")
        self.assertEqual(APP_CREDIT, "Developed by Papers")
        self.assertIn(APP_NAME, texts)
        self.assertIn("STUDENT GRADE PLANNER", texts)
        self.assertNotIn("NEAR EAST UNIVERSITY", texts)
        # The ECTS warning is shown prominently before the start button.
        self.assertIn(ECTS_NOTICE_TEXT, texts)
        self.assertEqual(app.welcome_notice_label.cget("text"), ECTS_NOTICE_TEXT)

    def test_header_tagline_is_replaced_by_the_credit(self) -> None:
        app = self.app
        self.assertEqual(app.credit_label.cget("text"), "Developed by Papers")
        on_header = [
            str(widget.cget("text"))
            for widget in app._themed_widgets["on_header"]
            if isinstance(widget, tk.Label)
        ]
        self.assertNotIn(
            "Estimate your GPA from predicted grades or scores and ECTS credit hours.",
            on_header,
        )
        self.assertFalse(
            any(
                "Estimate your GPA" in text
                for text in _collect_texts(app)
            )
        )
        # Once in the main header and once in the welcome band.
        self.assertEqual(on_header.count("Developed by Papers"), 2)

    def test_credit_sits_on_the_right_side_of_the_header(self) -> None:
        app = self.app
        controls = app.theme_light_button.master.master.master
        self.assertIs(app.credit_label.master, controls)
        self.assertEqual(str(app.credit_label.pack_info().get("anchor")), "e")
        # The brand block on the left no longer carries the credit line.
        brand_texts = _collect_texts(app.logo_canvas.master)
        self.assertNotIn("Developed by Papers", brand_texts)
        self.assertIn(APP_NAME, brand_texts)
        self.assertIn("STUDENT GRADE PLANNER", brand_texts)
        # The credit is in the same right-hand block as the theme switch.
        self.assertIn(app.theme_light_button, _all_widgets(controls))

    def test_window_is_branded_without_any_university_name(self) -> None:
        app = self.app
        self.assertEqual(app.title(), f"{APP_NAME} {APP_VERSION}")
        self.assertEqual(app.title(), "GPA Calculator 0.9 Beta")
        all_texts = _collect_texts(app)
        for forbidden in ("Near East", "NEAR EAST", "NEU", "University"):
            self.assertFalse(
                any(forbidden in text for text in all_texts), forbidden
            )
        self.assertEqual(len(app.logo_canvas.find_all()) >= 4, True)
        self.assertFalse(hasattr(app, "_logo_photo"))

    def test_finish_welcome_starts_first_semester_and_saves(self) -> None:
        app = self.app
        self.assertEqual(app._finish_welcome(), "break")
        self.assertFalse(app._welcome_visible)
        self.assertEqual(app.welcome_frame.winfo_manager(), "")
        self.assertTrue(app._onboarded)
        self.assertEqual(app.feedback_label.cget("text"), PREVIEW_HINT_GRADE)
        self.assertEqual(app.gpa_value_label.cget("text"), "\u2014")
        self.assertEqual(len(app.semesters), 1)
        self.assertEqual(app.semesters[0].name, "1st Semester")
        self.assertEqual(app.courses, [])
        self.assertTrue(os.path.exists(self.session_path))
        saved = load_session(self.session_path)
        self.assertIs(saved["onboarded"], True)
        self.assertEqual(
            saved["semesters"], [{"name": "1st Semester", "courses": []}]
        )
        # Calling it again is harmless.
        self.assertEqual(app._finish_welcome(), "break")

    def test_return_key_starts_only_while_welcome_is_visible(self) -> None:
        app = self.app
        self.assertEqual(app._on_welcome_return(), "break")
        self.assertFalse(app._welcome_visible)
        self.assertIsNone(app._on_welcome_return())

    def test_welcome_theme_toggle_repaints_welcome_and_header(self) -> None:
        app = self.app
        self.assertEqual(app.theme_name, THEME_LIGHT)
        self.assertTrue(app.welcome_theme_light_button.instate(["selected"]))
        self.assertFalse(app.welcome_theme_dark_button.instate(["selected"]))

        app.welcome_theme_dark_button.invoke()
        self.assertEqual(app.theme_name, THEME_DARK)
        self.assertTrue(app.welcome_theme_dark_button.instate(["selected"]))
        self.assertTrue(app.theme_dark_button.instate(["selected"]))
        self.assertEqual(app.welcome_frame.cget("bg").lower(), DARK_THEME.bg.lower())
        for widget in app._themed_widgets["window_title"]:
            self.assertEqual(widget.cget("bg").lower(), DARK_THEME.bg.lower())
            self.assertEqual(widget.cget("fg").lower(), DARK_THEME.ink.lower())

        app.welcome_theme_light_button.invoke()
        self.assertEqual(app.theme_name, THEME_LIGHT)
        self.assertTrue(app.welcome_theme_light_button.instate(["selected"]))
        self.assertTrue(app.theme_light_button.instate(["selected"]))
        self.assertEqual(app.welcome_frame.cget("bg").lower(), LIGHT_THEME.bg.lower())

    def test_welcome_is_skipped_without_a_session_path(self) -> None:
        try:
            other = GpaCalculatorApp()
        except tk.TclError as exc:  # pragma: no cover
            self.skipTest(f"Tkinter display is unavailable: {exc}")
        try:
            other.withdraw()
            self.assertFalse(other._welcome_visible)
            self.assertEqual(other.welcome_frame.winfo_manager(), "")
            self.assertTrue(other._onboarded)
        finally:
            other.destroy()

    def test_reopening_after_starting_skips_welcome(self) -> None:
        app = self.app
        app._finish_welcome()
        app._on_close()
        second = self._make_app()
        self.assertFalse(second._welcome_visible)
        self.assertEqual(second.welcome_frame.winfo_manager(), "")
        self.assertTrue(second._onboarded)
        self.assertEqual(second.semester_var.get(), "1st Semester")
        self.assertEqual(second.courses, [])

    def test_closing_on_welcome_without_starting_shows_it_again(self) -> None:
        self.app._on_close()
        saved = load_session(self.session_path)
        self.assertIs(saved["onboarded"], False)
        second = self._make_app()
        self.assertTrue(second._welcome_visible)
        self.assertEqual(second.welcome_frame.winfo_manager(), "place")
        self.assertEqual(second.welcome_start_button.cget("text"), "Start with my 1st Semester")

    def test_adding_a_course_dismisses_welcome_and_marks_onboarded(self) -> None:
        app = self.app
        app.mode_grade_button.invoke()
        app.name_var.set("Calculus")
        app.grade_var.set("BA")
        app.credits_var.set("4")
        app._add_course()
        self.assertFalse(app._welcome_visible)
        self.assertTrue(app._onboarded)
        self.assertEqual([c.name for c in app.courses], ["Calculus"])

    def test_legacy_v1_session_skips_welcome_and_keeps_courses(self) -> None:
        course = create_course_from_grade("Calculus", "BA", "4")
        legacy = {
            "version": 1,
            "theme": THEME_LIGHT,
            "courses": [
                {
                    "name": course.name,
                    "grade": course.grade,
                    "credits": course.credits,
                    "score": None,
                }
            ],
            "previous_gpa": "3.50",
            "previous_credits": "30",
        }
        with open(self.session_path, "w", encoding="utf-8") as handle:
            json.dump(legacy, handle)
        second = self._make_app()
        self.assertFalse(second._welcome_visible)
        self.assertTrue(second._onboarded)
        self.assertEqual([s.name for s in second.semesters], ["1st Semester"])
        self.assertEqual([c.name for c in second.courses], ["Calculus"])
        self.assertEqual(second.gpa_value_label.cget("text"), "3.50")
        # Old manual previous-GPA fields are ignored: the boxes no longer exist
        # and a single semester has no CGPA to combine yet.
        self.assertFalse(hasattr(second, "previous_gpa_var"))
        self.assertFalse(hasattr(second, "previous_credits_var"))
        self.assertEqual(second.cgpa_value_label.cget("text"), "\u2014")
        self.assertEqual(second.cgpa_note_label.cget("text"), CGPA_HINT_NO_SEMESTER)

    def test_multi_semester_session_restores_and_resaves_everything(self) -> None:
        def raw(name: str, grade: str, credits: float) -> dict[str, object]:
            return {"name": name, "grade": grade, "credits": credits, "score": None}

        data = {
            "version": 2,
            "theme": THEME_DARK,
            "geometry": "",
            "onboarded": True,
            "semesters": [
                {"name": "Fall 2026", "courses": [raw("Calculus", "AA", 5.0)]},
                {"name": "Spring 2027", "courses": [raw("Physics", "BB", 5.0)]},
            ],
            "active_semester": 1,
            "courses": [raw("Physics", "BB", 5.0)],
            "target_gpa": "3.50",
            "target_remaining_ects": "30",
        }
        with open(self.session_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

        app = self._make_app()
        self.assertFalse(app._welcome_visible)
        self.assertTrue(app._onboarded)
        self.assertEqual(app.theme_name, THEME_DARK)
        self.assertEqual([s.name for s in app.semesters], ["Fall 2026", "Spring 2027"])
        self.assertEqual(app.active_semester_index, 1)
        self.assertEqual(app.semester_var.get(), "Spring 2027")
        self.assertEqual(app.semester_combo.current(), 1)
        self.assertEqual(
            tuple(app.semester_combo.cget("values")), ("Fall 2026", "Spring 2027")
        )
        self.assertEqual([c.name for c in app.courses], ["Physics"])
        self.assertEqual(app.gpa_value_label.cget("text"), "3.00")
        self.assertEqual(app.total_credits_label.cget("text"), "5")
        # (20 + 15) / 10 = 3.50 across both semesters.
        self.assertEqual(app.cgpa_value_label.cget("text"), "3.50")
        self.assertEqual(app.cgpa_note_label.cget("text"), "All 2 semesters \u00b7 10 ECTS")
        self.assertEqual(
            app.semester_summary_label.cget("text"),
            "2 semesters \u00b7 10 ECTS \u00b7 CGPA 3.50",
        )
        # Target planner fields are restored and calculated immediately.
        self.assertEqual(app.target_gpa_var.get(), "3.50")
        self.assertEqual(app.target_remaining_ects_var.get(), "30")
        self.assertEqual(
            app.target_semester_hero_label.cget("text"), "3.58"
        )
        self.assertEqual(
            app.target_semester_status_label.cget("text"), "ON TRACK"
        )
        self.assertEqual(
            app.target_semester_plan_label.cget("text"),
            "in your remaining 30 ECTS to reach your 3.50 target.",
        )
        self.assertEqual(
            app.target_cgpa_plan_label.cget("text"),
            "Need a 3.50 average in your remaining 30 ECTS to reach 3.50.",
        )
        self.assertEqual(
            app.target_cgpa_status_label.cget("text"), "ON TRACK"
        )
        self.assertEqual(app.target_cgpa_panel.winfo_manager(), "pack")

        app._select_semester(0)
        self.assertEqual(app.semester_var.get(), "Fall 2026")
        self.assertEqual(app.semester_combo.current(), 0)
        self.assertEqual([c.name for c in app.courses], ["Calculus"])
        self.assertEqual(app.gpa_value_label.cget("text"), "4.00")
        self.assertEqual(app.cgpa_value_label.cget("text"), "3.50")
        # The semester plan follows the active semester; the CGPA plan does not.
        self.assertEqual(
            app.target_semester_hero_label.cget("text"), "3.42"
        )
        self.assertEqual(
            app.target_cgpa_plan_label.cget("text"),
            "Need a 3.50 average in your remaining 30 ECTS to reach 3.50.",
        )

        app._select_semester(1)
        app._on_close()
        saved = load_session(self.session_path)
        self.assertEqual(saved["version"], 2)
        self.assertIs(saved["onboarded"], True)
        self.assertEqual(saved["theme"], THEME_DARK)
        self.assertEqual(saved["active_semester"], 1)
        self.assertEqual([s["name"] for s in saved["semesters"]], ["Fall 2026", "Spring 2027"])
        self.assertEqual(saved["semesters"][0]["courses"][0]["name"], "Calculus")
        self.assertEqual(saved["courses"][0]["name"], "Physics")
        self.assertEqual(saved["target_gpa"], "3.50")
        self.assertEqual(saved["target_remaining_ects"], "30")
        self.assertNotIn("previous_gpa", saved)
        self.assertNotIn("previous_credits", saved)

    def test_out_of_range_active_semester_is_clamped(self) -> None:
        data = {
            "version": 2,
            "onboarded": True,
            "semesters": [
                {"name": "Fall 2026", "courses": []},
                {"name": "Spring 2027", "courses": []},
            ],
            "active_semester": 99,
        }
        with open(self.session_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        app = self._make_app()
        self.assertEqual(app.active_semester_index, 1)
        self.assertEqual(app.semester_var.get(), "Spring 2027")
        self.assertEqual(app.semester_combo.current(), 1)

        data["active_semester"] = "1"
        with open(self.session_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        second = self._make_app()
        self.assertEqual(second.active_semester_index, 0)
        self.assertEqual(second.semester_var.get(), "Fall 2026")


class TargetPlannerUiTests(unittest.TestCase):
    """The Target GPA tab in the bottom-right card."""

    def setUp(self) -> None:
        try:
            self.app = GpaCalculatorApp()
        except tk.TclError as exc:  # pragma: no cover - only on display-less systems
            self.skipTest(f"Tkinter display is unavailable: {exc}")
        self.app.withdraw()

    def tearDown(self) -> None:
        if getattr(self, "app", None) is not None:
            try:
                self.app.destroy()
            except tk.TclError:
                pass

    def add_grade(self, name: str, grade: str, credits: str) -> None:
        if self.app.mode_var.get() != MODE_GRADE:
            self.app.mode_grade_button.invoke()
        self.app.name_var.set(name)
        self.app.grade_var.set(grade)
        self.app.credits_var.set(credits)
        self.app._add_course()

    def test_card_starts_on_grading_scale_and_switches_to_target_tab(self) -> None:
        app = self.app
        self.assertEqual(app.planner_tab_var.get(), PLANNER_SCALE)
        self.assertEqual(app.scale_body.winfo_manager(), "pack")
        self.assertEqual(app.target_body.winfo_manager(), "")
        self.assertEqual(app.planner_note_label.cget("text"), "4.00 = highest")
        self.assertTrue(app.scale_tab_button.instate(["selected"]))
        self.assertFalse(app.target_tab_button.instate(["selected"]))
        # The scale stays built even while the other tab is showing.
        self.assertEqual(len(app.scale_tree.get_children()), len(GRADE_OPTIONS))
        self.assertEqual(
            app.scale_tree.item("NA", "values"),
            ("No score", "NA", "0.0", "F"),
        )

        app.target_tab_button.invoke()
        self.assertEqual(app.planner_tab_var.get(), PLANNER_TARGET)
        self.assertEqual(app.scale_body.winfo_manager(), "")
        self.assertEqual(app.target_body.winfo_manager(), "pack")
        self.assertEqual(app.planner_note_label.cget("text"), "Plan ahead")
        self.assertTrue(app.target_tab_button.instate(["selected"]))
        self.assertEqual(
            app.target_plan_hint_label.cget("text"), TARGET_HINT_DEFAULT
        )
        # The result tile starts as a friendly placeholder, not a dash.
        self.assertEqual(
            app.target_semester_plan_label.cget("text"), TARGET_TILE_EMPTY
        )
        self.assertEqual(
            str(app.target_semester_plan_label.cget("fg")).lower(),
            LIGHT_THEME.muted.lower(),
        )
        self.assertEqual(app.target_semester_hero_label.cget("text"), "\u2014")
        self.assertEqual(app.target_semester_status_label.cget("text"), "")
        self.assertEqual(app.target_semester_hero_caption_label.cget("text"), "")
        self.assertEqual(app.target_cgpa_plan_label.cget("text"), "\u2014")
        self.assertEqual(app.target_cgpa_status_label.cget("text"), "")
        # With a single semester only the semester tile is shown.
        self.assertEqual(app.target_cgpa_panel.winfo_manager(), "")
        self.assertEqual(
            app.target_cgpa_caption_label.cget("text"),
            "ALL SEMESTERS \u00b7 CGPA",
        )
        # Plain-language labels for the two inputs and the two result tiles.
        self.assertEqual(
            app.target_gpa_label.cget("text"), "TARGET GPA (0.00\u20134.00)"
        )
        self.assertEqual(
            app.target_remaining_ects_label.cget("text"), "ECTS LEFT TO GRADE"
        )
        # The entries are empty and use the normal field style.
        self.assertEqual(app.target_gpa_var.get(), "")
        self.assertEqual(app.target_remaining_ects_var.get(), "")
        self.assertEqual(str(app.target_gpa_entry.cget("style")), "TEntry")
        self.assertEqual(
            str(app.target_remaining_ects_entry.cget("style")), "TEntry"
        )
        # Quick picks for common targets and a disabled Clear button.
        self.assertEqual(
            [str(chip.cget("text")) for chip in app.target_quick_buttons],
            list(TARGET_QUICK_PICKS),
        )
        for chip in app.target_quick_buttons:
            self.assertFalse(chip.instate(["selected"]))
        self.assertTrue(app.target_clear_button.instate(["disabled"]))

        app.scale_tab_button.invoke()
        self.assertEqual(app.planner_tab_var.get(), PLANNER_SCALE)
        self.assertEqual(app.scale_body.winfo_manager(), "pack")
        self.assertEqual(app.target_body.winfo_manager(), "")
        self.assertEqual(app.planner_note_label.cget("text"), "4.00 = highest")

    def test_typing_a_target_updates_the_plan_live(self) -> None:
        app = self.app
        self.add_grade("Calculus", "AA", "5")  # 20 pts, 4.00 GPA
        app.target_gpa_var.set("3.50")
        app.target_remaining_ects_var.set("5")
        # (3.50 x 10 - 20) / 5 = 3.00
        self.assertEqual(app.target_semester_hero_label.cget("text"), "3.00")
        self.assertEqual(
            app.target_semester_hero_caption_label.cget("text"), "average needed"
        )
        self.assertEqual(
            app.target_semester_status_label.cget("text"), "ON TRACK"
        )
        self.assertEqual(
            app.target_semester_plan_label.cget("text"),
            "in your remaining 5 ECTS to reach your 3.50 target.",
        )
        self.assertEqual(
            str(app.target_semester_hero_label.cget("fg")).lower(),
            LIGHT_THEME.accent_text.lower(),
        )
        self.assertEqual(
            str(app.target_semester_status_label.cget("fg")).lower(),
            LIGHT_THEME.accent_text.lower(),
        )
        self.assertEqual(
            str(app.target_semester_plan_label.cget("fg")).lower(),
            LIGHT_THEME.ink.lower(),
        )
        self.assertEqual(app.target_plan_hint_label.cget("text"), TARGET_HINT_VALID)
        self.assertEqual(app.target_cgpa_plan_label.cget("text"), "\u2014")
        self.assertEqual(app.target_cgpa_panel.winfo_manager(), "")
        self.assertTrue(app.target_clear_button.instate(["!disabled"]))

        # Clearing the target keeps the remaining value -> asks for a target.
        app.target_gpa_var.set("")
        self.assertEqual(
            app.target_plan_hint_label.cget("text"), TARGET_HINT_MISSING_TARGET
        )
        self.assertEqual(
            str(app.target_plan_hint_label.cget("fg")).lower(),
            LIGHT_THEME.danger_text.lower(),
        )
        self.assertEqual(
            str(app.target_gpa_entry.cget("style")), "Invalid.TEntry"
        )
        self.assertEqual(
            str(app.target_remaining_ects_entry.cget("style")), "TEntry"
        )
        self.assertEqual(app.target_semester_hero_label.cget("text"), "\u2014")
        self.assertEqual(app.target_semester_status_label.cget("text"), "")
        self.assertEqual(
            app.target_semester_plan_label.cget("text"), TARGET_TILE_FIX
        )
        self.assertEqual(
            str(app.target_semester_plan_label.cget("fg")).lower(),
            LIGHT_THEME.muted.lower(),
        )
        self.assertEqual(app.target_cgpa_plan_label.cget("text"), "\u2014")

        # Both boxes wrong -> both are outlined, and the first error is shown.
        app.target_gpa_var.set("9")
        app.target_remaining_ects_var.set("-1")
        self.assertEqual(
            app.target_plan_hint_label.cget("text"),
            "Target GPA must be between 0 and 4.",
        )
        self.assertEqual(
            str(app.target_gpa_entry.cget("style")), "Invalid.TEntry"
        )
        self.assertEqual(
            str(app.target_remaining_ects_entry.cget("style")), "Invalid.TEntry"
        )
        # Fixing the target leaves only the remaining box highlighted.
        app.target_gpa_var.set("3.50")
        self.assertEqual(
            app.target_plan_hint_label.cget("text"),
            "Remaining ECTS cannot be negative.",
        )
        self.assertEqual(str(app.target_gpa_entry.cget("style")), "TEntry")
        self.assertEqual(
            str(app.target_remaining_ects_entry.cget("style")), "Invalid.TEntry"
        )
        app.target_remaining_ects_var.set("")
        # 4.00 already clears the 3.50 target with nothing left to grade.
        self.assertEqual(app.target_semester_hero_label.cget("text"), "Reached")
        self.assertEqual(
            app.target_semester_hero_caption_label.cget("text"),
            "your average is 4.00",
        )
        self.assertEqual(
            app.target_semester_status_label.cget("text"), "TARGET MET"
        )
        self.assertEqual(
            str(app.target_semester_hero_label.cget("fg")).lower(),
            LIGHT_THEME.accent_text.lower(),
        )
        self.assertEqual(str(app.target_gpa_entry.cget("style")), "TEntry")
        self.assertEqual(
            str(app.target_remaining_ects_entry.cget("style")), "TEntry"
        )

    def test_quick_picks_and_clear_button(self) -> None:
        app = self.app
        self.add_grade("Calculus", "AA", "5")  # 20 pts, 4.00 GPA
        app.target_tab_button.invoke()
        app.target_remaining_ects_var.set("10")
        self.assertEqual(
            app.target_plan_hint_label.cget("text"), TARGET_HINT_MISSING_TARGET
        )

        chips = {str(chip.cget("text")): chip for chip in app.target_quick_buttons}
        self.assertEqual(set(chips), set(TARGET_QUICK_PICKS))
        # Clicking a chip fills the target box and lights the chip up.
        chips["3.50"].invoke()
        self.assertEqual(app.target_gpa_var.get(), "3.50")
        self.assertTrue(chips["3.50"].instate(["selected"]))
        self.assertFalse(chips["3.00"].instate(["selected"]))
        self.assertEqual(app.target_semester_hero_label.cget("text"), "3.25")
        self.assertEqual(
            app.target_semester_plan_label.cget("text"),
            "in your remaining 10 ECTS to reach your 3.50 target.",
        )
        self.assertTrue(app.target_clear_button.instate(["!disabled"]))

        # A typed target that matches a chip selects it too; any other value
        # leaves every chip unselected.
        app.target_gpa_var.set("3.00")
        self.assertTrue(chips["3.00"].instate(["selected"]))
        self.assertFalse(chips["3.50"].instate(["selected"]))
        app.target_gpa_var.set("3.25")
        for chip in app.target_quick_buttons:
            self.assertFalse(chip.instate(["selected"]))

        # Clear empties both boxes and returns the friendly placeholder.
        app.target_clear_button.invoke()
        self.assertEqual(app.target_gpa_var.get(), "")
        self.assertEqual(app.target_remaining_ects_var.get(), "")
        self.assertEqual(
            app.target_plan_hint_label.cget("text"), TARGET_HINT_DEFAULT
        )
        self.assertEqual(
            app.target_semester_plan_label.cget("text"), TARGET_TILE_EMPTY
        )
        self.assertEqual(app.target_semester_hero_label.cget("text"), "\u2014")
        self.assertEqual(app.target_semester_status_label.cget("text"), "")
        self.assertTrue(app.target_clear_button.instate(["disabled"]))
        for chip in app.target_quick_buttons:
            self.assertFalse(chip.instate(["selected"]))
        self.assertEqual(str(app.target_gpa_entry.cget("style")), "TEntry")
        self.assertEqual(
            str(app.target_remaining_ects_entry.cget("style")), "TEntry"
        )

    def test_cgpa_row_appears_once_another_semester_has_grades(self) -> None:
        app = self.app
        self.add_grade("Calculus", "AA", "5")  # 20 pts
        app._new_semester()
        self.add_grade("Physics", "BB", "5")  # 15 pts
        app.target_gpa_var.set("3.50")
        app.target_remaining_ects_var.set("10")
        # Semester: (3.50 x 15 - 15) / 10 = 3.75
        self.assertEqual(app.target_semester_hero_label.cget("text"), "3.75")
        self.assertEqual(
            app.target_semester_status_label.cget("text"), "ON TRACK"
        )
        self.assertEqual(
            app.target_semester_plan_label.cget("text"),
            "in your remaining 10 ECTS to reach your 3.50 target.",
        )
        # CGPA: (3.50 x 20 - 35) / 10 = 3.50
        self.assertEqual(
            app.target_cgpa_plan_label.cget("text"),
            "Need a 3.50 average in your remaining 10 ECTS to reach 3.50.",
        )
        self.assertEqual(app.target_cgpa_panel.winfo_manager(), "pack")
        self.assertEqual(app.target_cgpa_caption_label.cget("text"),
                         "ALL SEMESTERS \u00b7 CGPA")
        self.assertEqual(
            app.target_cgpa_status_label.cget("text"), "ON TRACK"
        )
        self.assertEqual(
            str(app.target_cgpa_status_label.cget("fg")).lower(),
            LIGHT_THEME.accent_text.lower(),
        )
        self.assertEqual(
            str(app.target_cgpa_plan_label.cget("fg")).lower(),
            LIGHT_THEME.ink.lower(),
        )
        self.assertEqual(
            str(app.target_cgpa_plan_label.cget("bg")).lower(),
            LIGHT_THEME.mode_bg.lower(),
        )
        # Clearing the inputs hides the CGPA tile again.
        app.target_gpa_var.set("")
        app.target_remaining_ects_var.set("")
        self.assertEqual(app.target_cgpa_panel.winfo_manager(), "")
        self.assertEqual(app.target_cgpa_plan_label.cget("text"), "\u2014")
        self.assertEqual(app.target_cgpa_status_label.cget("text"), "")

    def test_impossible_secured_achieved_and_short_plans_are_toned(self) -> None:
        app = self.app
        self.add_grade("Calculus", "CC", "5")  # 10 pts, 2.00 GPA
        app.target_gpa_var.set("4.00")
        app.target_remaining_ects_var.set("5")
        # (4.00 x 10 - 10) / 5 = 6.00 -> impossible; best = (10 + 20) / 10 = 3.00
        self.assertEqual(
            app.target_semester_hero_label.cget("text"), "Not reachable"
        )
        self.assertEqual(
            app.target_semester_hero_caption_label.cget("text"),
            "best possible is 3.00",
        )
        self.assertEqual(
            app.target_semester_status_label.cget("text"), "OUT OF REACH"
        )
        self.assertEqual(
            app.target_semester_plan_label.cget("text"),
            "even straight A's in your remaining 5 ECTS.",
        )
        self.assertEqual(
            str(app.target_semester_hero_label.cget("fg")).lower(),
            LIGHT_THEME.danger_text.lower(),
        )
        self.assertEqual(
            str(app.target_semester_status_label.cget("fg")).lower(),
            LIGHT_THEME.danger_text.lower(),
        )

        app.target_gpa_var.set("2.00")
        self.assertEqual(app.target_semester_hero_label.cget("text"), "2.00")
        self.assertEqual(
            app.target_semester_plan_label.cget("text"),
            "in your remaining 5 ECTS to reach your 2.00 target.",
        )
        app.target_gpa_var.set("1.00")
        # (1.00 x 10 - 10) / 5 = 0 -> already secured, any grades will do.
        self.assertEqual(
            app.target_semester_hero_label.cget("text"), "Any grades"
        )
        self.assertEqual(
            app.target_semester_hero_caption_label.cget("text"),
            "you've already secured it",
        )
        self.assertEqual(
            app.target_semester_status_label.cget("text"), "SECURED"
        )
        self.assertEqual(
            app.target_semester_plan_label.cget("text"),
            "even the lowest grades in your remaining 5 ECTS "
            "keep you at 1.00 or above.",
        )
        self.assertEqual(
            str(app.target_semester_hero_label.cget("fg")).lower(),
            LIGHT_THEME.accent_text.lower(),
        )

        # No ECTS left: either the target is reached or we are short of it.
        app.target_remaining_ects_var.set("")
        app.target_gpa_var.set("2.00")
        self.assertEqual(
            app.target_semester_hero_label.cget("text"), "Reached"
        )
        self.assertEqual(
            app.target_semester_hero_caption_label.cget("text"),
            "your average is 2.00",
        )
        self.assertEqual(
            app.target_semester_status_label.cget("text"), "TARGET MET"
        )
        self.assertEqual(
            app.target_semester_plan_label.cget("text"),
            "You have no ECTS left to grade.",
        )
        self.assertEqual(
            str(app.target_semester_status_label.cget("fg")).lower(),
            LIGHT_THEME.accent_text.lower(),
        )
        app.target_gpa_var.set("3.50")
        self.assertEqual(
            app.target_semester_hero_label.cget("text"), "1.50 short"
        )
        self.assertEqual(
            app.target_semester_status_label.cget("text"), "1.50 SHORT"
        )
        self.assertEqual(
            app.target_semester_plan_label.cget("text"),
            "Enter the ECTS you still have to grade to close the gap.",
        )
        self.assertEqual(
            str(app.target_semester_hero_label.cget("fg")).lower(),
            LIGHT_THEME.muted.lower(),
        )
        self.assertEqual(
            str(app.target_semester_status_label.cget("fg")).lower(),
            LIGHT_THEME.muted.lower(),
        )

        # No graded ECTS yet, remaining ECTS entered: any target is reachable.
        with patch("gpa_calculator.messagebox.askyesno", return_value=True):
            app._clear_all()
        app.target_gpa_var.set("3.00")
        app.target_remaining_ects_var.set("30")
        self.assertEqual(app.target_semester_hero_label.cget("text"), "3.00")
        self.assertEqual(
            app.target_semester_plan_label.cget("text"),
            "in your remaining 30 ECTS to reach your 3.00 target.",
        )
        self.assertEqual(app.target_cgpa_plan_label.cget("text"), "\u2014")
        self.assertEqual(app.target_cgpa_panel.winfo_manager(), "")

    def test_invalid_target_or_remaining_shows_an_error_hint(self) -> None:
        app = self.app
        self.add_grade("Calculus", "AA", "5")
        cases = (
            ("4.5", "10", "Target GPA must be between 0 and 4.", "target"),
            ("abc", "10", "Target GPA must be a number.", "target"),
            ("", "10", TARGET_HINT_MISSING_TARGET, "target"),
            ("3.5", "-1", "Remaining ECTS cannot be negative.", "remaining"),
            ("3.5", "lots", "Remaining ECTS must be a number.", "remaining"),
        )
        for target, remaining, message, bad_field in cases:
            with self.subTest(target=target, remaining=remaining):
                app.target_gpa_var.set(target)
                app.target_remaining_ects_var.set(remaining)
                self.assertEqual(
                    app.target_plan_hint_label.cget("text"), message
                )
                self.assertEqual(
                    str(app.target_plan_hint_label.cget("fg")).lower(),
                    LIGHT_THEME.danger_text.lower(),
                )
                # Only the box that needs fixing is outlined in red.
                self.assertEqual(
                    str(app.target_gpa_entry.cget("style")),
                    "Invalid.TEntry" if bad_field == "target" else "TEntry",
                )
                self.assertEqual(
                    str(app.target_remaining_ects_entry.cget("style")),
                    "Invalid.TEntry" if bad_field == "remaining" else "TEntry",
                )
                # The tile keeps its calm placeholder and points at the box.
                self.assertEqual(
                    app.target_semester_plan_label.cget("text"), TARGET_TILE_FIX
                )
                self.assertEqual(app.target_semester_hero_label.cget("text"), "\u2014")
                self.assertEqual(app.target_semester_status_label.cget("text"), "")
                self.assertEqual(app.target_cgpa_plan_label.cget("text"), "\u2014")
                self.assertEqual(app.target_cgpa_panel.winfo_manager(), "")
                self.assertTrue(app.target_clear_button.instate(["!disabled"]))

        # A valid pair clears the red outline and shows the plan again.
        app.target_gpa_var.set("3.5")
        app.target_remaining_ects_var.set("10")
        self.assertEqual(str(app.target_gpa_entry.cget("style")), "TEntry")
        self.assertEqual(
            str(app.target_remaining_ects_entry.cget("style")), "TEntry"
        )
        self.assertNotEqual(
            app.target_semester_plan_label.cget("text"), TARGET_TILE_FIX
        )

        # Clearing both returns to the neutral invitation, with muted colours.
        app.target_gpa_var.set("")
        app.target_remaining_ects_var.set("")
        self.assertEqual(app.target_plan_hint_label.cget("text"), TARGET_HINT_DEFAULT)
        self.assertEqual(
            str(app.target_plan_hint_label.cget("fg")).lower(),
            LIGHT_THEME.muted.lower(),
        )
        self.assertEqual(
            app.target_semester_plan_label.cget("text"), TARGET_TILE_EMPTY
        )
        self.assertEqual(
            str(app.target_semester_plan_label.cget("fg")).lower(),
            LIGHT_THEME.muted.lower(),
        )
        self.assertTrue(app.target_clear_button.instate(["disabled"]))

    def test_plan_colours_follow_the_theme(self) -> None:
        app = self.app
        self.add_grade("Calculus", "CC", "5")  # 10 pts, 2.00 GPA
        app.target_gpa_var.set("3.00")
        app.target_remaining_ects_var.set("5")
        # (3.00 x 10 - 10) / 5 = 4.00 -> on track.
        self.assertEqual(
            str(app.target_semester_hero_label.cget("fg")).lower(),
            LIGHT_THEME.accent_text.lower(),
        )
        self.assertEqual(
            str(app.target_semester_status_label.cget("fg")).lower(),
            LIGHT_THEME.accent_text.lower(),
        )
        self.assertEqual(
            str(app.target_semester_panel.cget("bg")).lower(),
            LIGHT_THEME.mode_bg.lower(),
        )
        self.assertEqual(
            str(app.target_canvas.cget("bg")).lower(),
            LIGHT_THEME.card.lower(),
        )
        app.set_theme(THEME_DARK)
        self.assertEqual(
            str(app.target_semester_hero_label.cget("fg")).lower(),
            DARK_THEME.accent_text.lower(),
        )
        self.assertEqual(
            str(app.target_semester_status_label.cget("fg")).lower(),
            DARK_THEME.accent_text.lower(),
        )
        self.assertEqual(
            str(app.target_semester_panel.cget("bg")).lower(),
            DARK_THEME.mode_bg.lower(),
        )
        self.assertEqual(
            str(app.target_canvas.cget("bg")).lower(),
            DARK_THEME.card.lower(),
        )
        # Impossible plans switch the answer and status to the danger colour.
        app.target_gpa_var.set("4.00")
        self.assertEqual(
            app.target_semester_status_label.cget("text"), "OUT OF REACH"
        )
        self.assertEqual(
            str(app.target_semester_hero_label.cget("fg")).lower(),
            DARK_THEME.danger_text.lower(),
        )
        # Invalid input turns the hint red and leaves the answer muted.
        app.target_gpa_var.set("4.5")
        self.assertEqual(
            str(app.target_plan_hint_label.cget("fg")).lower(),
            DARK_THEME.danger_text.lower(),
        )
        self.assertEqual(
            str(app.target_semester_hero_label.cget("fg")).lower(),
            DARK_THEME.muted.lower(),
        )
        app.set_theme(THEME_LIGHT)
        self.assertEqual(
            str(app.target_plan_hint_label.cget("fg")).lower(),
            LIGHT_THEME.danger_text.lower(),
        )
        app.target_gpa_var.set("4.00")
        self.assertEqual(
            str(app.target_semester_hero_label.cget("fg")).lower(),
            LIGHT_THEME.danger_text.lower(),
        )

    def test_planner_scrolls_when_window_is_short(self) -> None:
        app = self.app
        self.add_grade("Calculus", "AA", "5")
        app._new_semester()
        self.add_grade("Physics", "BB", "5")
        app.target_tab_button.invoke()
        app.target_gpa_var.set("3.50")
        app.target_remaining_ects_var.set("10")
        app.minsize(1, 1)
        # Geometry only settles on a mapped window.
        app.deiconify()
        try:
            for _ in range(4):
                app.update_idletasks()
                app.update()

            # Tall enough: everything fits and no scrollbar is shown.
            app.geometry("1050x800+40+40")
            for _ in range(4):
                app.update_idletasks()
                app.update()
            self.assertEqual(app.winfo_height(), 800)
            self.assertEqual(app.target_scrollbar.winfo_manager(), "")
            self.assertLessEqual(
                app.target_content.winfo_reqheight(),
                app.target_canvas.winfo_height() + 1,
            )
            self.assertAlmostEqual(app.target_canvas.yview()[0], 0.0, places=2)

            # Short window: the same rows scroll instead of being clipped.
            app.geometry("1050x680+40+40")
            for _ in range(4):
                app.update_idletasks()
                app.update()
            self.assertEqual(app.winfo_height(), 680)
            self.assertEqual(app.target_scrollbar.winfo_manager(), "pack")
            self.assertGreater(
                app.target_content.winfo_reqheight(),
                app.target_canvas.winfo_height(),
            )
            self.assertLess(app.target_canvas.yview()[0], 0.5)
            app.target_canvas.yview_moveto(1.0)
            app.update_idletasks()
            self.assertAlmostEqual(app.target_canvas.yview()[1], 1.0, places=2)
            # The bottom hint becomes reachable when scrolled down.
            canvas_bottom = (
                app.target_canvas.winfo_rooty() + app.target_canvas.winfo_height()
            )
            self.assertLessEqual(
                app.target_plan_hint_label.winfo_rooty()
                + app.target_plan_hint_label.winfo_height(),
                canvas_bottom + 1,
            )
            app.target_canvas.yview_moveto(0.0)
            app.update_idletasks()
            self.assertAlmostEqual(app.target_canvas.yview()[0], 0.0, places=2)

            # Back to a tall window: the scrollbar goes away and snaps to top.
            app.target_canvas.yview_moveto(1.0)
            app.update_idletasks()
            app.geometry("1050x800+40+40")
            for _ in range(4):
                app.update_idletasks()
                app.update()
            self.assertEqual(app.target_scrollbar.winfo_manager(), "")
            self.assertAlmostEqual(app.target_canvas.yview()[0], 0.0, places=2)
        finally:
            app.withdraw()


class AnimationAndShortcutTests(unittest.TestCase):
    """The GPA meter, count-up animation, shortcuts and hover hints."""

    def setUp(self) -> None:
        try:
            self.app = GpaCalculatorApp()
        except tk.TclError as exc:  # pragma: no cover - only on display-less systems
            self.skipTest(f"Tkinter display is unavailable: {exc}")
        self.app.withdraw()

    def tearDown(self) -> None:
        if getattr(self, "app", None) is not None:
            try:
                self.app.destroy()
            except tk.TclError:
                pass

    def add_grade(self, name: str, grade: str, credits: str) -> None:
        if self.app.mode_var.get() != MODE_GRADE:
            self.app.mode_grade_button.invoke()
        self.app.name_var.set(name)
        self.app.grade_var.set(grade)
        self.app.credits_var.set(credits)
        self.app._add_course()

    def pump(self, app: GpaCalculatorApp, seconds: float = 0.05) -> None:
        end = time.time() + seconds
        while time.time() < end:
            app.update()
            time.sleep(0.01)

    def pump_until_settled(
        self, app: GpaCalculatorApp, timeout: float = 2.5
    ) -> None:
        end = time.time() + timeout
        while app._anim_jobs and time.time() < end:
            app.update()
            time.sleep(0.01)
        app.update()

    def meter_fills(self, app: GpaCalculatorApp) -> list[str]:
        app.update_idletasks()
        return [
            str(app.gpa_meter.itemcget(item, "fill"))
            for item in app.gpa_meter.find_all()
        ]

    def test_hidden_window_shows_settled_values_and_meter_immediately(self) -> None:
        app = self.app
        self.add_grade("Calculus", "AA", "5")  # 4.00, full meter
        self.assertEqual(app.gpa_value_label.cget("text"), "4.00")
        self.assertEqual(app._gpa_meter_fraction, 1.0)
        self.assertEqual(app._anim_jobs, {})
        fills = self.meter_fills(app)
        self.assertEqual(len(fills), 2)  # track + fill
        self.assertEqual(fills[0].lower(), LIGHT_THEME.result_track.lower())
        self.assertEqual(fills[1].lower(), LIGHT_THEME.result_bar.lower())

        self.add_grade("Physics", "BB", "5")  # (20 + 15) / 10 = 3.50
        self.assertEqual(app.gpa_value_label.cget("text"), "3.50")
        self.assertAlmostEqual(app._gpa_meter_fraction, 0.875)
        self.assertEqual(len(self.meter_fills(app)), 2)

        with patch("gpa_calculator.messagebox.askyesno", return_value=True):
            app._clear_all()
        self.assertEqual(app.gpa_value_label.cget("text"), "\u2014")
        self.assertEqual(app._gpa_meter_fraction, 0.0)
        # Only the track remains when there is no GPA to show.
        self.assertEqual(len(self.meter_fills(app)), 1)

    def test_meter_and_values_repaint_with_the_theme(self) -> None:
        app = self.app
        self.add_grade("Calculus", "AA", "5")
        self.assertEqual(str(app.gpa_meter.cget("bg")).lower(), LIGHT_THEME.result_bg.lower())
        app.set_theme(THEME_DARK)
        self.assertEqual(str(app.gpa_meter.cget("bg")).lower(), DARK_THEME.result_bg.lower())
        fills = [fill.lower() for fill in self.meter_fills(app)]
        self.assertEqual(fills[0], DARK_THEME.result_track.lower())
        self.assertEqual(fills[1], DARK_THEME.result_bar.lower())
        app.set_theme(THEME_LIGHT)
        fills = [fill.lower() for fill in self.meter_fills(app)]
        self.assertEqual(fills[1], LIGHT_THEME.result_bar.lower())

    def test_visible_window_counts_gpa_and_cgpa_up_to_the_final_values(self) -> None:
        app = self.app
        app.deiconify()
        app.update()
        self.add_grade("Calculus", "AA", "5")
        self.assertIn("gpa", app._anim_jobs)
        self.pump_until_settled(app)
        self.assertEqual(app.gpa_value_label.cget("text"), "4.00")
        self.assertAlmostEqual(app._gpa_meter_fraction, 1.0)

        self.add_grade("Physics", "BB", "5")
        self.assertIn("gpa", app._anim_jobs)
        self.pump_until_settled(app)
        self.assertEqual(app.gpa_value_label.cget("text"), "3.50")
        self.assertAlmostEqual(app._gpa_meter_fraction, 0.875)

        app._new_semester()
        self.add_grade("Physics II", "BB", "5")
        self.assertIn("gpa", app._anim_jobs)
        self.assertIn("cgpa", app._anim_jobs)
        self.pump_until_settled(app)
        # (20 + 15 + 15) / (5 + 5 + 5) = 50 / 15 = 3.33
        self.assertEqual(app.gpa_value_label.cget("text"), "3.00")
        self.assertEqual(app.cgpa_value_label.cget("text"), "3.33")
        self.assertEqual(app._anim_values["gpa"], 3.0)
        self.assertAlmostEqual(app._anim_values["cgpa"], 50.0 / 15.0)
        self.assertEqual(app._anim_jobs, {})

    def test_withdrawing_mid_animation_settles_the_labels(self) -> None:
        app = self.app
        app.deiconify()
        app.update()
        self.add_grade("Calculus", "AA", "5")
        self.assertIn("gpa", app._anim_jobs)
        app.withdraw()
        self.assertEqual(app._anim_jobs, {})
        self.assertEqual(app.gpa_value_label.cget("text"), "4.00")
        self.assertAlmostEqual(app._gpa_meter_fraction, 1.0)
        # Further changes while hidden are instant again.
        self.add_grade("Physics", "BB", "5")
        self.assertEqual(app.gpa_value_label.cget("text"), "3.50")
        self.assertEqual(app._anim_jobs, {})

    def test_welcome_preview_animates_once_when_visible(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            visible = GpaCalculatorApp(session_path=os.path.join(folder, "s.json"))
            try:
                self.assertTrue(visible._welcome_visible)
                self.assertEqual(
                    visible.welcome_preview_value_label.cget("text"), "3.85"
                )
                # The count-up is scheduled for just after the window appears.
                self.assertIn("welcome_start", visible._anim_jobs)
                visible.update()
                self.pump_until_settled(visible, timeout=3.5)
                self.assertEqual(
                    visible.welcome_preview_value_label.cget("text"), "3.85"
                )
                self.assertNotIn("welcome", visible._anim_jobs)
                self.assertNotIn("welcome_start", visible._anim_jobs)
            finally:
                visible.destroy()

            hidden = GpaCalculatorApp(session_path=os.path.join(folder, "h.json"))
            try:
                hidden.withdraw()
                self.assertEqual(
                    hidden.welcome_preview_value_label.cget("text"), "3.85"
                )
                self.assertNotIn("welcome_start", hidden._anim_jobs)
                self.pump(hidden, 0.05)
                self.assertEqual(
                    hidden.welcome_preview_value_label.cget("text"), "3.85"
                )
            finally:
                hidden.destroy()

    def test_keyboard_shortcuts_change_semesters(self) -> None:
        app = self.app
        self.add_grade("A", "AA", "2")
        self.assertEqual(app._on_new_semester_key(), "break")
        self.assertEqual([s.name for s in app.semesters], ["1st Semester", "2nd Semester"])
        self.add_grade("B", "BB", "3")
        self.assertEqual(app._on_previous_semester_key(), "break")
        self.assertEqual(app.active_semester_index, 0)
        self.assertEqual(app._on_previous_semester_key(), "break")  # already first
        self.assertEqual(app.active_semester_index, 0)
        self.assertEqual(app._on_next_semester_key(), "break")
        self.assertEqual(app.active_semester_index, 1)
        self.assertEqual(app._on_next_semester_key(), "break")  # already last
        self.assertEqual(app.active_semester_index, 1)
        self.assertEqual(app._on_new_semester_key(), "break")
        self.assertEqual(app.active_semester_index, 2)
        self.assertEqual(app.semesters[2].name, "3rd Semester")

        # While editing, the shortcuts are ignored.
        app._select_semester(0)
        app.course_tree.selection_set("0")
        app._start_edit()
        self.assertEqual(app._on_new_semester_key(), "break")
        self.assertEqual(app._on_next_semester_key(), "break")
        self.assertEqual(app._on_previous_semester_key(), "break")
        self.assertEqual(len(app.semesters), 3)
        self.assertEqual(app.active_semester_index, 0)

    def test_shortcuts_are_ignored_while_welcome_is_visible(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            app = GpaCalculatorApp(session_path=os.path.join(folder, "s.json"))
            try:
                app.withdraw()
                self.assertTrue(app._welcome_visible)
                self.assertEqual(app._on_new_semester_key(), "break")
                self.assertEqual(app._on_next_semester_key(), "break")
                self.assertEqual(app._on_previous_semester_key(), "break")
                self.assertEqual(len(app.semesters), 1)
                self.assertEqual(app.active_semester_index, 0)
            finally:
                app.destroy()

    def test_semester_controls_have_hover_hints(self) -> None:
        app = self.app
        texts = [tip.text for tip in app._tooltips]
        self.assertEqual(len(texts), 19)
        self.assertTrue(any("Previous semester" in text for text in texts))
        self.assertTrue(any("Next semester" in text for text in texts))
        self.assertTrue(any("Ctrl+N" in text for text in texts))
        self.assertTrue(any("Mr. Papers" in text for text in texts))
        self.assertTrue(any("Pick a course" in text for text in texts))
        self.assertTrue(any("letter grade (AA to FF, or NA)" in text for text in texts))
        self.assertTrue(any("score out of 100" in text for text in texts))
        self.assertTrue(any("between 0.00 and 4.00" in text for text in texts))
        self.assertTrue(any("not graded yet" in text for text in texts))
        self.assertTrue(any("Copy this semester" in text for text in texts))
        self.assertTrue(any("CSV file" in text for text in texts))
        self.assertTrue(any("Load subjects" in text for text in texts))
        self.assertTrue(any("every semester" in text for text in texts))
        self.assertTrue(any("CGPA graph" in text or "CGPA after every semester" in text for text in texts))

    def test_tooltip_shows_while_visible_and_hides_again(self) -> None:
        app = self.app
        app.deiconify()
        app.update()
        try:
            tip = app._tooltips[0]
            tip._show()
            self.assertIsNotNone(tip._window)
            assert tip._window is not None
            labels = [
                child
                for child in tip._window.winfo_children()
                if isinstance(child, tk.Label)
            ]
            self.assertEqual(labels[0].cget("text"), tip.text)
            tip._hide()
            self.assertIsNone(tip._window)
        finally:
            for tip in app._tooltips:
                tip._hide()


class AssistantTests(unittest.TestCase):
    """The stick-man guide at the bottom of the Courses card."""

    def setUp(self) -> None:
        try:
            self.app = GpaCalculatorApp()
        except tk.TclError as exc:  # pragma: no cover - only on display-less systems
            self.skipTest(f"Tkinter display is unavailable: {exc}")
        self.app.withdraw()
        self.app.set_assistant_enabled(True, save=False)

    def tearDown(self) -> None:
        if getattr(self, "app", None) is not None:
            try:
                self.app.destroy()
            except tk.TclError:
                pass

    # -- helpers ------------------------------------------------------------

    def add_grade(self, name: str, grade: str, credits: str) -> None:
        app = self.app
        if app.mode_var.get() != MODE_GRADE:
            app.mode_grade_button.invoke()
        app.name_var.set(name)
        app.grade_var.set(grade)
        app.credits_var.set(credits)
        app._add_course()

    def tip_key(self) -> str:
        return self.app._assistant_tip.key

    def reset_tip_pacing(self) -> None:
        """Let the next automatic update show its tip immediately in tests."""
        self.app._assistant_tip_countdown = 0

    def assert_verdict(self, metric: str, value: float) -> None:
        tip = self.app._assistant_tip
        self.assertEqual(tip.metric, metric)
        self.assertIsNotNone(tip.value)
        self.assertEqual(f"{tip.value:.2f}", f"{value:.2f}")

    def canvas_fills(self, tag: str) -> set[str]:
        canvas = self.app.assistant_canvas
        return {
            str(canvas.itemcget(item, "fill")).upper()
            for item in canvas.find_withtag(tag)
        }

    # -- placement and drawing ---------------------------------------------

    def _is_descendant(self, widget: tk.Misc, ancestor: tk.Misc) -> bool:
        current: tk.Misc | None = widget
        while current is not None:
            if current is ancestor:
                return True
            current = getattr(current, "master", None)
        return False

    def test_assistant_opens_in_his_own_window_with_initial_greeting(self) -> None:
        app = self.app
        window = app._assistant_window
        self.assertIsNotNone(window)
        self.assertEqual(window.winfo_class(), "Toplevel")
        self.assertIs(app.assistant_frame.master, window)
        self.assertEqual(app.assistant_canvas.winfo_manager(), "pack")
        self.assertEqual(window.winfo_manager(), "wm")
        # He is no longer inside the Courses card; the card keeps its own
        # title row, actions and table, and the table gets all the extra room.
        inner = app.course_tree.master.master
        slaves = [str(widget) for widget in inner.pack_slaves()]
        self.assertEqual(len(slaves), 3)  # title row, actions, table
        self.assertNotIn(str(app.assistant_frame), slaves)
        self.assertIsNot(app.assistant_frame.master, inner)
        # The Hide/Show button now sits in the top header next to Theme.
        self.assertTrue(
            self._is_descendant(app.assistant_toggle_button, app.header_frame)
        )
        self.assertFalse(
            self._is_descendant(app.assistant_toggle_button, inner)
        )
        self.assertEqual(
            int(app.assistant_canvas.cget("height")),
            app.px(ASSISTANT_CANVAS_HEIGHT),
        )
        self.assertEqual(
            int(app.assistant_canvas.cget("width")),
            app.px(ASSISTANT_WINDOW_WIDTH),
        )

        self.assertEqual(self.tip_key(), "greeting")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_WAVE)
        self.assertIn("GPA assistant", app._assistant_tip.text)
        self.assertIn("Mister Papers", app._assistant_tip.text)
        self.assertIn("first subject", app._assistant_tip.text)
        self.assertTrue(app.assistant_canvas.find_withtag("assistant-mascot"))
        self.assertEqual(
            len(app.assistant_canvas.find_withtag("assistant-bubble")), 1
        )
        self.assertTrue(app.assistant_canvas.find_withtag("assistant-text"))

    def test_speech_bubble_sits_above_the_mascot(self) -> None:
        app = self.app
        app._set_assistant_tip(ASSISTANT_TIPS["ects"])
        app.update_idletasks()
        canvas = app.assistant_canvas
        bubble = canvas.bbox("assistant-bubble")
        tail = canvas.bbox("assistant-tail")
        mascot = canvas.bbox("assistant-mascot")
        for box in (bubble, tail, mascot):
            self.assertIsNotNone(box)
        assert bubble is not None and tail is not None and mascot is not None
        # Bubble on top, tail under it, mascot below the tail: the bubble
        # never overlaps him.
        self.assertLessEqual(bubble[3], mascot[1])
        self.assertLessEqual(tail[1], mascot[1])
        self.assertGreaterEqual(tail[3], bubble[3] - 1)
        self.assertGreater(tail[1], bubble[1])
        # Bigger and body-centred in his tall window.
        self.assertGreaterEqual(mascot[3] - mascot[1], app.px(240))
        geometry = app._assistant_geometry
        assert geometry is not None
        ox, oy, k = geometry
        self.assertAlmostEqual(
            ox + 100.0 * k,
            app.px(ASSISTANT_WINDOW_WIDTH) / 2.0,
            delta=1.0,
        )
        self.assertEqual(oy, app.px(ASSISTANT_CANVAS_HEIGHT) - app.px(5) - app.px(ASSISTANT_MASCOT_HEIGHT))
        # Everything stays inside his window.
        bbox = canvas.bbox("all")
        assert bbox is not None
        self.assertGreaterEqual(bbox[0], 0)
        self.assertGreaterEqual(bbox[1], 0)
        self.assertLessEqual(bbox[2], app.px(ASSISTANT_WINDOW_WIDTH))
        self.assertLessEqual(bbox[3], app.px(ASSISTANT_CANVAS_HEIGHT))

    def test_assistant_window_opens_to_the_right_of_the_main_window(self) -> None:
        app = self.app
        app.minsize(1, 1)
        app.geometry("1050x800+30+30")
        app.deiconify()
        try:
            app.update()
            window = app._assistant_window
            assert window is not None
            self.assertEqual(window.state(), "normal")
            self.assertTrue(window.winfo_ismapped())
            self.assertGreaterEqual(
                window.winfo_x(),
                app.winfo_x() + app.winfo_width(),
            )
            self.assertLessEqual(
                window.winfo_x() + window.winfo_width(),
                app.winfo_screenwidth(),
            )
            self.assertGreater(window.winfo_height(), app.winfo_height() // 2)
            # Moving the app takes his window along.
            app.geometry("1050x800+80+40")
            app.update()
            self.assertGreaterEqual(
                window.winfo_x(),
                app.winfo_x() + app.winfo_width(),
            )
        finally:
            app.withdraw()
        # Hiding the app hides his window too; showing it brings him back.
        self.assertEqual(app._assistant_window.state(), "withdrawn")
        app.deiconify()
        try:
            app.update()
            self.assertEqual(app._assistant_window.state(), "normal")
        finally:
            app.withdraw()

    def test_canvas_draws_mascot_bubble_and_bold_tip_prefix(self) -> None:
        app, theme = self.app, LIGHT_THEME
        app._update_assistant("edit_hint")
        canvas = app.assistant_canvas

        bubble = canvas.find_withtag("assistant-bubble")
        self.assertEqual(len(bubble), 1)
        self.assertEqual(
            str(canvas.itemcget(bubble[0], "outline")).upper(),
            theme.accent.upper(),
        )
        self.assertEqual(
            str(canvas.itemcget(bubble[0], "fill")).upper(),
            theme.card.upper(),
        )
        self.assertTrue(canvas.find_withtag("assistant-tail"))

        # Every word of the tip is on the canvas, in order, with "Tip:" first.
        words = [
            canvas.itemcget(item, "text")
            for item in canvas.find_withtag("assistant-text")
        ]
        self.assertEqual(words, app._assistant_tip.text.split())
        self.assertEqual(words[0], "Tip:")
        first = canvas.find_withtag("assistant-text")[0]
        self.assertEqual(
            str(canvas.itemcget(first, "fill")).upper(),
            theme.accent_text.upper(),
        )
        bold_font = tkfont.Font(root=app, font=canvas.itemcget(first, "font"))
        self.assertEqual(bold_font.actual("weight"), "bold")
        second = canvas.find_withtag("assistant-text")[1]
        self.assertEqual(
            str(canvas.itemcget(second, "fill")).upper(), theme.ink.upper()
        )
        body_font = tkfont.Font(root=app, font=canvas.itemcget(second, "font"))
        self.assertEqual(body_font.actual("weight"), "normal")

        # The mascot uses the approved burgundy (plus gold props and the
        # card colour inside the head), and the tip lightbulb is drawn.
        fills = self.canvas_fills("assistant-mascot")
        fills.discard("")  # arc items have an outline, not a fill
        self.assertTrue(fills <= {theme.accent.upper(), theme.result_bar.upper(), theme.card.upper()})
        self.assertIn(theme.accent.upper(), fills)
        self.assertIn(theme.result_bar.upper(), fills)  # the lightbulb

    def test_all_tip_texts_fit_the_bubble(self) -> None:
        app = self.app
        canvas = app.assistant_canvas
        allowed_poses = {
            ASSISTANT_POSE_WAVE,
            ASSISTANT_POSE_TIP,
            ASSISTANT_POSE_THUMBS,
            ASSISTANT_POSE_THINK,
            ASSISTANT_POSE_SMUG,
            ASSISTANT_POSE_CROSS,
        }
        self.assertEqual(
            {tip.pose for tip in ASSISTANT_TIPS.values()}, allowed_poses
        )
        # The hidden-spot lines have their own keys and poses, and never show
        # up in the normal tip tour.
        self.assertEqual(
            ASSISTANT_PRIVATE_KEYS, ("stop", "warning_1", "warning_2", "warning_3")
        )
        for key in ASSISTANT_PRIVATE_KEYS:
            self.assertIn(key, ASSISTANT_TIPS)
            self.assertEqual(ASSISTANT_TIPS[key].pose, ASSISTANT_POSE_CROSS)
            self.assertNotIn(key, ASSISTANT_TOUR)
        for key in ASSISTANT_TOUR:
            if key == "verdict":
                # A pseudo-key resolved live into a GPA / CGPA verdict.
                continue
            self.assertIn(key, ASSISTANT_TIPS)
        wrap_width = (
            app.px(ASSISTANT_WINDOW_WIDTH)
            - 2 * app.px(6)
            - 2 * app.px(12)
        )
        for key, tip in ASSISTANT_TIPS.items():
            self.assertEqual(tip.key, key)
            with self.subTest(tip=key):
                # The speech bubble spans his 320 px wide window; every tip
                # must fit in the bubble in at most three lines.
                lines = app._wrap_assistant_text(tip.text, wrap_width)
                self.assertLessEqual(len(lines), 3)
                self.assertEqual(
                    " ".join(word for line in lines for word, _ in line),
                    tip.text,
                )
                for line in lines:
                    width = sum(
                        (app._assistant_bold_font if bold else app._assistant_regular_font).measure(word)
                        for word, bold in line
                    ) + app._assistant_regular_font.measure(" ") * (len(line) - 1)
                    self.assertLessEqual(width, wrap_width)

                app._set_assistant_tip(tip)
                self.assertEqual(self.tip_key(), key)
                self.assertTrue(canvas.find_withtag("assistant-mascot"))
                self.assertTrue(canvas.find_withtag("assistant-text"))
                bbox = canvas.bbox("all")
                self.assertIsNotNone(bbox)
                assert bbox is not None
                self.assertGreaterEqual(bbox[0], 0)
                self.assertGreaterEqual(bbox[1], 0)
                self.assertLessEqual(bbox[2], app.px(ASSISTANT_WINDOW_WIDTH))
                self.assertLessEqual(bbox[3], app.px(ASSISTANT_CANVAS_HEIGHT))
                bubble = canvas.bbox("assistant-bubble")
                mascot = canvas.bbox("assistant-mascot")
                assert bubble is not None and mascot is not None
                self.assertLessEqual(bubble[3], mascot[1])

    # -- contextual tips ----------------------------------------------------

    def test_after_first_subject_tips_are_paced_and_input_skips_gpa_commentary(
        self,
    ) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")
        self.assertEqual(self.tip_key(), "first_subject")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

        # A contextual update may show the live verdict once...
        self.reset_tip_pacing()
        app._update_assistant()
        self.assertEqual(self.tip_key(), "verdict_elite")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assert_verdict("GPA", 3.50)
        self.assertEqual(
            app._assistant_tip.text, ASSISTANT_VERDICT_TEMPLATES["elite"][0]
        )

        # ...but the same automatic update never repeats or replaces it with
        # an unrelated fallback tip.
        app._update_assistant()
        self.assertEqual(self.tip_key(), "verdict_elite")

        # Adding another course gets its normal reaction, not a GPA verdict.
        self.reset_tip_pacing()
        self.add_grade("Physics", "AA", "3")
        self.assertEqual(self.tip_key(), "added")
        self.assertFalse(self.tip_key().startswith("verdict_"))

    def test_tips_are_paced_and_greeting_never_returns_automatically(self) -> None:
        app = self.app
        self.assertEqual(self.tip_key(), "greeting")
        # An empty automatic context has no greeting to fall back to.
        self.assertIsNone(app._contextual_assistant_tip())

        self.add_grade("Calculus", "BA", "4")
        self.assertEqual(self.tip_key(), "first_subject")
        # The next three interactions stay quiet while the tip cooldown runs.
        for name in ("Physics", "Lab", "Chemistry"):
            self.add_grade(name, "AA", "3")
            self.assertEqual(self.tip_key(), "first_subject")
        # The fourth interaction after the tip earns another fresh line.
        self.add_grade("Biology", "AA", "3")
        self.assertEqual(self.tip_key(), "added")
        # Errors still react immediately even while pacing is cooling down.
        app.name_var.set("Broken")
        app.grade_var.set("BB")
        app._add_course()  # missing ECTS
        self.assertEqual(self.tip_key(), "add_error")

    def test_zero_ects_added_gives_zero_ects_tip_once(self) -> None:
        app = self.app
        self.add_grade("Seminar", "AA", "0")
        self.assertEqual(self.tip_key(), "zero_ects")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THINK)
        self.assertIn("zero ECTS", app._assistant_tip.text)

        # Repeating the same automatic context does not repeat the tip.
        app._update_assistant()
        self.assertEqual(self.tip_key(), "zero_ects")

        # Adding a normal subject gets a fresh reaction, not a GPA verdict.
        self.reset_tip_pacing()
        self.add_grade("Calculus", "BA", "4")
        self.assertEqual(self.tip_key(), "added")
        self.assertFalse(self.tip_key().startswith("verdict_"))
        app._update_assistant()
        self.assertEqual(self.tip_key(), "added")

        # Removing the 0-ECTS subject is a removal reaction; the contextual
        # verdict appears only once it is requested and still fresh.
        self.reset_tip_pacing()
        app.course_tree.selection_set("0")
        app._remove_selected()
        self.assertEqual(self.tip_key(), "removed")
        self.reset_tip_pacing()
        app._update_assistant()
        self.assertEqual(self.tip_key(), "verdict_elite")
        self.assert_verdict("GPA", 3.50)

    def test_invalid_add_asks_to_fix_field(self) -> None:
        app = self.app
        app.name_var.set("Physics")
        app.grade_var.set("BB")
        app._add_course()  # ECTS missing
        self.assertEqual(self.tip_key(), "add_error")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THINK)
        self.assertIn("fix that field", app._assistant_tip.text)
        self.assertTrue(app._feedback_is_error)

    def test_new_semester_blocked_when_empty_keeps_tip(self) -> None:
        app = self.app
        self.assertEqual(app._new_semester(), "break")
        self.assertEqual(len(app.semesters), 1)
        self.assertEqual(self.tip_key(), "greeting")

    def test_new_semester_and_delete_semester_tips(self) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")
        self.assertEqual(app._new_semester(), "break")
        self.assertEqual(self.tip_key(), "new_semester")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_WAVE)
        self.assertIn("CGPA", app._assistant_tip.text)

        # "first_subject" was already said earlier this session, so it stays
        # quiet instead of repeating it or pulling a fallback tip.
        self.add_grade("Physics", "AA", "3")
        self.assertNotEqual(self.tip_key(), "first_subject")
        self.assertEqual(self.tip_key(), "new_semester")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_WAVE)

        self.reset_tip_pacing()
        self.add_grade("Lab", "BB", "3")
        self.assertEqual(self.tip_key(), "added")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.reset_tip_pacing()
        app._update_assistant()
        self.assertEqual(self.tip_key(), "verdict_elite")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assert_verdict("CGPA", 3.50)  # (14 + 12 + 9) / 10

        with patch("gpa_calculator.messagebox.askyesno", return_value=True):
            self.assertEqual(app._delete_semester(), "break")
        self.assertEqual(self.tip_key(), "semester_deleted")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
        app._update_assistant()
        self.assertEqual(self.tip_key(), "semester_deleted")

    def test_copy_and_export_react(self) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")

        self.reset_tip_pacing()
        with patch.object(app, "clipboard_clear"), patch.object(
            app, "clipboard_append"
        ), patch.object(app, "update_idletasks"):
            app._copy_summary()
        self.assertEqual(self.tip_key(), "copied")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

        self.reset_tip_pacing()
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "gpa.csv")
            with patch(
                "gpa_calculator.filedialog.asksaveasfilename", return_value=target
            ):
                app._export_csv()
            self.assertTrue(os.path.exists(target))
        self.assertEqual(self.tip_key(), "exported")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

    def test_import_csv_reacts(self) -> None:
        app = self.app
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "semester.csv")
            with open(target, "w", encoding="utf-8-sig", newline="") as handle:
                handle.write(
                    courses_to_csv(
                        [create_course_from_grade("Calculus", "BA", "4")]
                    )
                )
            with patch(
                "gpa_calculator.filedialog.askopenfilename", return_value=target
            ):
                app._import_csv()
            self.assertEqual(self.tip_key(), "imported")
            self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
            self.assertEqual(len(app.courses), 1)

            broken = os.path.join(folder, "broken.csv")
            with open(broken, "w", encoding="utf-8", newline="") as handle:
                handle.write("not,a,grade,sheet\n")
            with patch(
                "gpa_calculator.filedialog.askopenfilename", return_value=broken
            ):
                app._import_csv()
            self.assertEqual(self.tip_key(), "import_error")
            self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THINK)
            self.assertEqual(len(app.courses), 1)

    def test_edit_save_cancel_remove_undo_and_clear_tips(self) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")
        self.reset_tip_pacing()
        self.add_grade("Physics", "AA", "3")
        self.assertEqual(self.tip_key(), "added")
        self.reset_tip_pacing()
        app._update_assistant()
        self.assertEqual(self.tip_key(), "verdict_elite")
        self.assert_verdict("GPA", 3.71)

        self.reset_tip_pacing()
        app.course_tree.selection_set("0")
        app._start_edit()
        self.assertEqual(self.tip_key(), "editing")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
        self.reset_tip_pacing()
        app._cancel_edit()
        self.assertEqual(self.tip_key(), "edit_cancelled")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)

        app.course_tree.selection_set("0")
        app._start_edit()
        app.grade_var.set("AA")
        self.reset_tip_pacing()
        app._add_course()
        self.assertEqual(self.tip_key(), "updated")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

        app.course_tree.selection_set("0")
        self.reset_tip_pacing()
        app._remove_selected()
        self.assertEqual(self.tip_key(), "removed")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
        self.reset_tip_pacing()
        self.assertEqual(app._undo(), "break")
        self.assertEqual(self.tip_key(), "undo")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

        self.reset_tip_pacing()
        with patch("gpa_calculator.messagebox.askyesno", return_value=True):
            app._clear_all()
        self.assertEqual(self.tip_key(), "cleared")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
        self.reset_tip_pacing()
        self.assertEqual(app._undo(), "break")
        # The already-used "undo" line is not repeated automatically.
        self.assertEqual(self.tip_key(), "cleared")
        self.assertFalse(self.tip_key().startswith("verdict_"))
        self.assertEqual(len(app.courses), 2)

    def test_course_list_tips_explain_how_to_change_ects(self) -> None:
        app = self.app
        cse = find_catalog_course(app.course_catalog, "CSE445")
        assert cse is not None

        # Picking a course says where its ECTS came from and that it can be
        # changed if the course uses a different value.
        app.name_var.set(cse.choice)
        app._on_course_chosen()
        self.assertEqual(self.tip_key(), "catalog_pick")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
        self.assertIn("ECTS", app._assistant_tip.text)
        self.assertIn("wrong", app._assistant_tip.text)
        self.assertIn("type", app._assistant_tip.text)

        # The very first subject keeps its special first-subject reaction.
        app.grade_var.set("BA")
        app._add_course()
        self.assertEqual(self.tip_key(), "first_subject")

        # Picking again keeps the earlier tip without repeating
        # "catalog_pick" automatically.
        app.name_var.set(cse.choice)
        app._on_course_chosen()
        self.assertEqual(self.tip_key(), "first_subject")
        app.grade_var.set("BB")
        self.reset_tip_pacing()
        app._add_course()
        self.assertEqual(self.tip_key(), "added_from_list")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assertIn("Double-click", ASSISTANT_TIPS["added_from_list"].text)
        self.assertFalse(self.tip_key().startswith("verdict_"))

        # A bare code finds the course and uses its ECTS.
        other = next(course for course in app.course_catalog if course.code != cse.code)
        app.name_var.set(other.code)
        app.grade_var.set("BB")
        self.reset_tip_pacing()
        app._add_course()
        self.assertEqual(
            [c.name for c in app.courses], [cse.subject, cse.subject, other.subject]
        )
        self.assertEqual(app.courses[2].credits, other.ects)
        self.assertEqual(self.tip_key(), "code_added")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assertIn("ECTS", ASSISTANT_TIPS["code_added"].text)

    def test_ects_fix_and_invalid_ects_tips(self) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")

        # An ECTS value that is not a number gets its own hint.
        app.name_var.set("Physics")
        app.grade_var.set("AA")
        app.credits_var.set("four")
        app._add_course()
        self.assertEqual(self.tip_key(), "ects_error")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THINK)
        self.assertIn("ECTS", app._assistant_tip.text)

        # Correcting the ECTS in edit mode is celebrated as an edit.
        app.name_var.set("")
        app.grade_var.set("")
        app.credits_var.set("")
        app.course_tree.selection_set("0")
        self.reset_tip_pacing()
        app._start_edit()
        self.assertEqual(self.tip_key(), "editing")
        app.credits_var.set("6")
        self.reset_tip_pacing()
        app._add_course()
        self.assertEqual(self.tip_key(), "ects_edited")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assertEqual(app.courses[0].credits, 6.0)

        # Setting it to 0 brings the 0-ECTS reminder; raising a 0-ECTS
        # subject above 0 confirms the fix, not a GPA verdict.
        app.course_tree.selection_set("0")
        app._start_edit()
        app.credits_var.set("0")
        app._add_course()
        self.assertEqual(self.tip_key(), "zero_ects")
        app.course_tree.selection_set("0")
        app._start_edit()
        app.credits_var.set("3")
        self.reset_tip_pacing()
        app._add_course()
        self.assertEqual(self.tip_key(), "ects_fixed")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assertEqual(app.courses[0].credits, 3.0)

    def test_mode_rename_delete_cancel_undo_and_empty_copy_tips(self) -> None:
        app = self.app
        app.mode_score_button.invoke()
        self.assertEqual(self.tip_key(), "score_mode")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
        self.reset_tip_pacing()
        app.mode_grade_button.invoke()
        self.assertEqual(self.tip_key(), "grade_mode")

        # Copy/export with an empty list ask for a subject first.
        app._copy_summary()
        self.assertEqual(self.tip_key(), "copy_empty")
        app._export_csv()
        self.assertEqual(self.tip_key(), "export_empty")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THINK)

        # Undo with nothing to restore says so once a subject exists.
        self.add_grade("Calculus", "BA", "4")
        self.assertEqual(self.tip_key(), "first_subject")
        self.assertEqual(app._undo(), "break")
        self.assertEqual(self.tip_key(), "undo_empty")

        # Cancelling Clear and Delete is acknowledged without changing data.
        self.reset_tip_pacing()
        with patch("gpa_calculator.messagebox.askyesno", return_value=False):
            app._clear_all()
        self.assertEqual(self.tip_key(), "clear_cancelled")
        self.assertEqual(len(app.courses), 1)

        self.reset_tip_pacing()
        with patch("gpa_calculator.simpledialog.askstring", return_value="Fall 2026"):
            app._rename_semester()
        self.assertEqual(self.tip_key(), "semester_renamed")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_WAVE)

        app._new_semester()
        self.add_grade("Physics", "AA", "3")
        self.reset_tip_pacing()
        with patch("gpa_calculator.messagebox.askyesno", return_value=False):
            app._delete_semester()
        self.assertEqual(self.tip_key(), "semester_delete_cancelled")
        self.assertEqual(len(app.semesters), 2)

    def test_removing_several_or_the_last_subject_has_its_own_tip(self) -> None:
        app = self.app
        self.add_grade("A", "AA", "2")
        self.add_grade("B", "BB", "3")
        self.add_grade("C", "CC", "4")
        app.update()
        app.course_tree.selection_set(("0", "1"))
        app.update()
        self.reset_tip_pacing()
        app._remove_selected()
        self.assertEqual(self.tip_key(), "removed_multiple")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
        self.assertEqual([c.name for c in app.courses], ["C"])

        self.reset_tip_pacing()
        self.assertEqual(app._undo(), "break")
        self.assertEqual(self.tip_key(), "undo")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        app.update()
        app.course_tree.selection_set(("0", "1"))
        app.update()
        app._remove_selected()
        # The removal line was already said, so the bubble stays quiet.
        self.assertEqual(self.tip_key(), "undo")
        self.assertFalse(self.tip_key().startswith("verdict_"))
        app.update()
        app.course_tree.selection_set("0")
        app.update()
        self.reset_tip_pacing()
        app._remove_selected()
        self.assertEqual(app.courses, [])
        self.assertEqual(self.tip_key(), "removed_last")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_WAVE)

    # -- target planner -----------------------------------------------------

    def test_target_planner_tips_follow_the_plan(self) -> None:
        app = self.app
        # One 10-ECTS subject with CC (2.0): 20 quality points.
        self.add_grade("Calculus", "CC", "10")
        self.reset_tip_pacing()
        app.target_tab_button.invoke()
        self.assertEqual(self.tip_key(), "target_tab")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)

        self.reset_tip_pacing()
        app.target_gpa_var.set("3.5")  # no remaining ECTS yet: 0.30 short
        self.assertEqual(self.tip_key(), "target_not_enough")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THINK)

        self.reset_tip_pacing()
        app.target_remaining_ects_var.set("10")  # would need 5.00
        self.assertEqual(self.tip_key(), "target_impossible")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THINK)

        self.reset_tip_pacing()
        app.target_remaining_ects_var.set("30")  # needs exactly 4.00
        self.assertEqual(self.tip_key(), "target_reachable")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

        self.reset_tip_pacing()
        app.target_gpa_var.set("0.5")  # 0.5 x 40 = 20 points: already secured
        self.assertEqual(self.tip_key(), "target_secured")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

        self.reset_tip_pacing()
        app.target_gpa_var.set("2.0")
        self.reset_tip_pacing()
        app.target_remaining_ects_var.set("0")  # 20 / 10 = 2.00 reached
        self.assertEqual(self.tip_key(), "target_achieved")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

        app.target_gpa_var.set("")
        # The generic target tip was already said, so it is not repeated.
        self.assertNotEqual(self.tip_key(), "target_tab")
        app.target_remaining_ects_var.set("")
        self.assertIsNone(app._assistant_plan)

        # An invalid target resets the plan without repeating the target tip.
        app.target_gpa_var.set("9")
        self.assertIsNone(app._assistant_plan)
        self.assertNotEqual(self.tip_key(), "target_tab")
        self.assertIn("between 0 and 4", app.target_plan_hint_label.cget("text"))

    def test_target_tips_need_the_target_tab_and_fall_back_to_state(self) -> None:
        app = self.app
        self.add_grade("Calculus", "CC", "10")
        app.target_gpa_var.set("3.5")
        app.target_remaining_ects_var.set("30")
        # Requesting the contextual tip on the scale tab shows the live
        # verdict; it is the contextual state, not a per-course comment.
        self.reset_tip_pacing()
        app._update_assistant()
        self.assertEqual(self.tip_key(), "verdict_warn")
        self.assert_verdict("GPA", 2.00)
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_SMUG)

        self.reset_tip_pacing()
        app.target_tab_button.invoke()
        self.assertEqual(self.tip_key(), "target_reachable")
        app.scale_tab_button.invoke()
        # The earlier verdict was already said and pacing keeps it quiet.
        self.assertEqual(self.tip_key(), "target_reachable")
        self.assertFalse(self.tip_key().startswith("verdict_"))

        # With a second semester the scale tab roasts or compliments the
        # CGPA, while the Target GPA tab keeps talking about the live plan.
        app._new_semester()
        self.add_grade("Physics", "AA", "10")
        self.reset_tip_pacing()
        app.scale_tab_button.invoke()
        self.assertEqual(self.tip_key(), "verdict_good")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assert_verdict("CGPA", 3.00)
        app.target_tab_button.invoke()
        # Already said in the same session; do not repeat it automatically.
        self.assertNotEqual(self.tip_key(), "target_reachable")

    # -- theme, clicking and voice -----------------------------------------

    def test_theme_switch_repaints_assistant_and_keeps_tip(self) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")
        self.assertEqual(self.tip_key(), "first_subject")
        canvas = app.assistant_canvas

        def check(theme: Theme, line: str, *, tip_prefix: bool = False) -> None:
            bubble = canvas.find_withtag("assistant-bubble")
            self.assertEqual(
                str(canvas.itemcget(bubble[0], "outline")).upper(), line.upper()
            )
            self.assertEqual(
                str(canvas.itemcget(bubble[0], "fill")).upper(),
                (theme.accent_soft if theme is DARK_THEME else theme.card).upper(),
            )
            self.assertEqual(
                str(canvas.cget("bg")).upper(), theme.card.upper()
            )
            fills = self.canvas_fills("assistant-mascot")
            self.assertIn(line.upper(), fills)
            expected = {theme.ink.upper()}
            if tip_prefix:
                expected.add(theme.accent_text.upper())
            self.assertEqual(
                {str(canvas.itemcget(item, "fill")).upper()
                 for item in canvas.find_withtag("assistant-text")},
                expected,
            )

        check(LIGHT_THEME, LIGHT_THEME.accent)
        app.theme_dark_button.invoke()
        self.assertEqual(app.theme_name, THEME_DARK)
        self.assertEqual(self.tip_key(), "first_subject")  # kept across the switch
        check(DARK_THEME, DARK_THEME.accent_text)

        # The bold "Tip:" prefix follows the theme too.
        self.reset_tip_pacing()
        app._update_assistant("edit_hint")
        first = canvas.find_withtag("assistant-text")[0]
        self.assertEqual(canvas.itemcget(first, "text"), "Tip:")
        self.assertEqual(
            str(canvas.itemcget(first, "fill")).upper(),
            DARK_THEME.accent_text.upper(),
        )
        app.theme_light_button.invoke()
        self.assertEqual(self.tip_key(), "edit_hint")
        first = canvas.find_withtag("assistant-text")[0]
        self.assertEqual(
            str(canvas.itemcget(first, "fill")).upper(),
            LIGHT_THEME.accent_text.upper(),
        )
        check(LIGHT_THEME, LIGHT_THEME.accent, tip_prefix=True)

    def test_clicking_assistant_cycles_general_tips(self) -> None:
        app = self.app
        self.assertEqual(self.tip_key(), "greeting")
        seen = []
        for _ in range(len(ASSISTANT_TOUR) + 1):
            self.assertEqual(app._on_assistant_clicked(), "break")
            seen.append(self.tip_key())
            self.assertEqual(app._assistant_tip, ASSISTANT_TIPS[self.tip_key()])
            self.assertEqual(app._assistant_override, self.tip_key())
            self.assertTrue(app.assistant_canvas.find_withtag("assistant-text"))
        self.assertEqual(
            seen,
            ["ects", "edit_hint", "cgpa", "verdict_empty", "ects"],
        )
        self.assertNotIn("greeting", seen)

        # After a reaction tip, clicking starts the tour from the first tip
        # and a later contextual request can show the live verdict.
        self.add_grade("Calculus", "BA", "4")
        self.assertEqual(self.tip_key(), "first_subject")
        app._on_assistant_clicked()
        self.assertEqual(self.tip_key(), "ects")
        self.reset_tip_pacing()
        app._update_assistant()
        self.assertEqual(self.tip_key(), "verdict_elite")
        self.assert_verdict("GPA", 3.50)
        self.assertIsNone(app._assistant_override)

        # The tour ends on a live roast or compliment.
        app._on_assistant_clicked()
        self.assertEqual(self.tip_key(), "ects")
        for expected in ("edit_hint", "cgpa"):
            self.assertEqual(app._on_assistant_clicked(), "break")
            self.assertEqual(self.tip_key(), expected)
        self.assertEqual(app._on_assistant_clicked(), "break")
        self.assertEqual(self.tip_key(), "verdict_elite")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assert_verdict("GPA", 3.50)
        self.assertEqual(app._assistant_override, "verdict_elite")
        self.assertEqual(app._on_assistant_clicked(), "break")
        self.assertEqual(self.tip_key(), "ects")

    def test_voice_clip_hook_uses_tip_keys(self) -> None:
        for asian, folder in ((False, "voice"), (True, "voice_asian")):
            paths = {
                key: assistant_voice_path(key, asian=asian)
                for key in ASSISTANT_TIPS
            }
            self.assertEqual(len(set(paths.values())), len(ASSISTANT_TIPS))
            for key, path in paths.items():
                with self.subTest(asian=asian, key=key):
                    self.assertEqual(os.path.basename(path), f"{key}.wav")
                    self.assertEqual(
                        os.path.basename(os.path.dirname(path)), folder
                    )
                    self.assertEqual(
                        os.path.basename(os.path.dirname(os.path.dirname(path))),
                        "assets",
                    )

        with tempfile.TemporaryDirectory() as folder:
            wav = os.path.join(folder, "ects.wav")
            with open(wav, "wb") as handle:
                handle.write(b"RIFF")
            fake = types.SimpleNamespace(
                PlaySound=Mock(),
                SND_FILENAME=1,
                SND_ASYNC=2,
                SND_NODEFAULT=4,
                SND_PURGE=8,
            )
            voice_path = Mock(return_value=wav)
            with patch("gpa_calculator.sys.platform", "win32"), patch.dict(
                sys.modules, {"winsound": fake}
            ), patch(
                "gpa_calculator.assistant_voice_path", voice_path
            ), patch.object(
                self.app, "_animations_enabled", return_value=True
            ):
                self.app._session_path = "session.json"
                self.app._startup_sound_played = True
                self.app._play_assistant_voice("ects")
                voice_path.assert_called_with("ects", asian=False)
                self.app._asian_mode = True
                self.app._play_assistant_voice("ects")
                voice_path.assert_called_with("ects", asian=True)
            fake.PlaySound.assert_any_call(None, 8)  # stop the previous clip
            fake.PlaySound.assert_any_call(wav, 1 | 2 | 4)

    def test_voice_waits_for_a_visible_window_and_needs_a_session(self) -> None:
        app = self.app
        with tempfile.TemporaryDirectory() as folder:
            wav = os.path.join(folder, "ects.wav")
            with open(wav, "wb") as handle:
                handle.write(b"RIFF")
            fake = types.SimpleNamespace(
                PlaySound=Mock(),
                SND_FILENAME=1,
                SND_ASYNC=2,
                SND_NODEFAULT=4,
                SND_PURGE=8,
            )
            with patch("gpa_calculator.sys.platform", "win32"), patch.dict(
                sys.modules, {"winsound": fake}
            ), patch("gpa_calculator.assistant_voice_path", return_value=wav):
                # Scripts and tests without a session path never make a sound.
                app._play_assistant_voice("ects")
                fake.PlaySound.assert_not_called()

                app._session_path = "session.json"
                # Withdrawn: remember the clip, do not play it yet.
                with patch.object(app, "_animations_enabled", return_value=False):
                    app._play_assistant_voice("ects")
                    app._on_window_mapped()
                fake.PlaySound.assert_not_called()
                self.assertEqual(app._assistant_voice_pending, "ects")

                # Once mapped and visible, the pending clip plays (isolate
                # this from the launch chime, which has its own test).
                app._startup_sound_played = True
                with patch.object(app, "_animations_enabled", return_value=True):
                    app._on_window_mapped()
                fake.PlaySound.assert_any_call(wav, 1 | 2 | 4)
                self.assertIsNone(app._assistant_voice_pending)

                # A tip with no recorded clip stays silent.
                fake.PlaySound.reset_mock()
                with patch(
                    "gpa_calculator.assistant_voice_path",
                    return_value=os.path.join(folder, "missing.wav"),
                ), patch.object(app, "_animations_enabled", return_value=True):
                    app._play_assistant_voice("greeting")
                fake.PlaySound.assert_not_called()

    def test_automatic_voice_never_repeats_but_clicking_does(self) -> None:
        app = self.app
        app._session_path = "session.json"
        spoken: list[str] = []
        with patch.object(
            app, "_play_assistant_voice", side_effect=spoken.append
        ):
            app._update_assistant("ects")
            app._update_assistant("ects")  # already said: fresh fallback
            app._draw_assistant()  # a repaint is silent too
            app._update_assistant("copied")
            app._update_assistant()  # fresh contextual/fallback tip
            app._update_assistant("copied")  # no fresh tip left: silent
            self.assertEqual(len(spoken), len(set(spoken)))
            # Clicking Mr. Papers on purpose may repeat a tip and its voice.
            app._on_assistant_clicked()
            first_click = app._assistant_tip.key
            self.assertEqual(spoken[-1], first_click)
        clicked: list[str] = []
        with patch.object(
            app, "_play_assistant_voice", side_effect=clicked.append
        ):
            for _ in range(len(ASSISTANT_TOUR) + 1):
                app._on_assistant_clicked()
        self.assertIn(first_click, clicked)
        self.assertEqual(len(clicked), len(ASSISTANT_TOUR) + 1)

    def test_first_greeting_queues_its_clip_until_the_window_maps(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            wav = os.path.join(folder, "greeting.wav")
            with open(wav, "wb") as handle:
                handle.write(b"RIFF")
            fake = types.SimpleNamespace(
                PlaySound=Mock(),
                SND_FILENAME=1,
                SND_ASYNC=2,
                SND_NODEFAULT=4,
                SND_PURGE=8,
            )
            with patch("gpa_calculator.sys.platform", "win32"), patch.dict(
                sys.modules, {"winsound": fake}
            ), patch("gpa_calculator.assistant_voice_path", return_value=wav), patch.object(
                GpaCalculatorApp, "_animations_enabled", return_value=False
            ):
                # Mr. Papers starts hidden, so nothing is drawn or spoken yet.
                app = GpaCalculatorApp(
                    session_path=os.path.join(folder, "session.json")
                )
                try:
                    self.assertFalse(app._assistant_enabled)
                    self.assertIsNone(app._assistant_spoken_key)
                    self.assertIsNone(app._assistant_voice_pending)
                    fake.PlaySound.assert_not_called()
                    # Showing him while the app is still hidden asks for the
                    # greeting clip; the hidden window remembers it instead
                    # of playing it.
                    app.set_assistant_enabled(True, save=False)
                    self.assertEqual(app._assistant_spoken_key, "greeting")
                    self.assertEqual(app._assistant_voice_pending, "greeting")
                    fake.PlaySound.assert_not_called()
                    app._startup_sound_played = True
                    with patch.object(
                        app, "_animations_enabled", return_value=True
                    ):
                        app._on_window_mapped()
                    fake.PlaySound.assert_any_call(wav, 1 | 2 | 4)
                    self.assertIsNone(app._assistant_voice_pending)
                finally:
                    app.destroy()

    def test_welcome_finish_greets_with_welcome_done_tip(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            app = GpaCalculatorApp(session_path=os.path.join(folder, "s.json"))
            try:
                app.withdraw()
                self.assertTrue(app._welcome_visible)
                self.assertEqual(app._assistant_tip.key, "greeting")
                self.assertEqual(app._finish_welcome(), "break")
                self.assertEqual(app._assistant_tip.key, "welcome_done")
                self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_WAVE)
                self.assertIn("first subject", app._assistant_tip.text)
                self.assertIn("Mister Papers", app._assistant_tip.text)
            finally:
                app.destroy()

    def test_returning_user_hears_welcome_back_on_every_open(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            session = os.path.join(folder, "session.json")
            first = GpaCalculatorApp(session_path=session)
            try:
                first.withdraw()
                self.assertTrue(first._welcome_visible)
                self.assertEqual(first._assistant_tip.key, "greeting")
                self.assertIsNone(first._assistant_voice_pending)
                first._finish_welcome()
                first.set_assistant_enabled(True)
            finally:
                first.destroy()

            wav = os.path.join(folder, "welcome_back.wav")
            with open(wav, "wb") as handle:
                handle.write(b"RIFF")
            missing_chime = os.path.join(folder, "missing_startup.wav")
            for launch in (1, 2):
                fake = types.SimpleNamespace(
                    PlaySound=Mock(),
                    SND_FILENAME=1,
                    SND_ASYNC=2,
                    SND_NODEFAULT=4,
                    SND_PURGE=8,
                )
                voice_path = Mock(return_value=wav)
                with patch("gpa_calculator.sys.platform", "win32"), patch.dict(
                    sys.modules, {"winsound": fake}
                ), patch(
                    "gpa_calculator.assistant_voice_path", voice_path
                ), patch(
                    "gpa_calculator.startup_sound_path", return_value=missing_chime
                ), patch.object(
                    GpaCalculatorApp, "_animations_enabled", return_value=True
                ):
                    app = GpaCalculatorApp(session_path=session)
                    try:
                        app.withdraw()
                        with self.subTest(launch=launch):
                            self.assertTrue(app._assistant_enabled)
                            self.assertEqual(app._assistant_tip.key, "welcome_back")
                            self.assertEqual(app._assistant_override, "welcome_back")
                            self.assertEqual(
                                app._assistant_tip.pose, ASSISTANT_POSE_WAVE
                            )
                            self.assertEqual(
                                app._assistant_tip.text,
                                ASSISTANT_TIPS["welcome_back"].text,
                            )
                            self.assertEqual(
                                app._assistant_voice_pending, "welcome_back"
                            )
                            voice_path.assert_any_call(
                                "welcome_back", asian=False
                            )
                            # Nothing plays before the window is visible.
                            fake.PlaySound.assert_not_called()
                            app._on_window_mapped()
                            fake.PlaySound.assert_any_call(wav, 1 | 2 | 4)
                            self.assertIsNone(app._assistant_voice_pending)
                    finally:
                        app.destroy()

    def test_welcome_back_uses_the_asian_voice_and_chinese_bubble(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            session = os.path.join(folder, "session.json")
            with open(session, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "version": 2,
                        "onboarded": True,
                        "assistant_enabled": True,
                        "asian_mode": True,
                        "courses": [],
                    },
                    handle,
                )
            wav = os.path.join(folder, "welcome_back.wav")
            with open(wav, "wb") as handle:
                handle.write(b"RIFF")
            missing_chime = os.path.join(folder, "missing_startup.wav")
            fake = types.SimpleNamespace(
                PlaySound=Mock(),
                SND_FILENAME=1,
                SND_ASYNC=2,
                SND_NODEFAULT=4,
                SND_PURGE=8,
            )
            voice_path = Mock(return_value=wav)
            with patch("gpa_calculator.sys.platform", "win32"), patch.dict(
                sys.modules, {"winsound": fake}
            ), patch("gpa_calculator.assistant_voice_path", voice_path), patch(
                "gpa_calculator.startup_sound_path", return_value=missing_chime
            ), patch.object(
                GpaCalculatorApp, "_animations_enabled", return_value=True
            ):
                app = GpaCalculatorApp(session_path=session)
                try:
                    app.withdraw()
                    self.assertEqual(app._assistant_tip.key, "welcome_back")
                    self.assertEqual(
                        app._assistant_tip.text, ASSISTANT_TIPS_ZH["welcome_back"]
                    )
                    self.assertEqual(app._assistant_voice_pending, "welcome_back")
                    voice_path.assert_any_call("welcome_back", asian=True)
                    app._on_window_mapped()
                    fake.PlaySound.assert_any_call(wav, 1 | 2 | 4)
                finally:
                    app.destroy()

    # -- optional toggle, roasts and compliments ----------------------------

    def test_assistant_toggle_hides_him_and_restores_him(self) -> None:
        app = self.app
        window = app._assistant_window
        self.assertTrue(app._assistant_enabled)
        self.assertEqual(app.assistant_frame.winfo_manager(), "pack")
        self.assertIs(app.assistant_frame.master, window)
        self.assertEqual(
            app.assistant_toggle_button.cget("text"), "Hide Mr. Papers"
        )
        self.assertIn("Hide Mr. Papers", app._assistant_toggle_tooltip.text)

        app.assistant_toggle_button.invoke()
        self.assertFalse(app._assistant_enabled)
        self.assertEqual(window.state(), "withdrawn")
        self.assertEqual(
            app.assistant_toggle_button.cget("text"), "Show Mr. Papers"
        )
        self.assertIn(
            "Bring Mr. Papers back", app._assistant_toggle_tooltip.text
        )
        # The course card keeps its three rows and the table never shrinks.
        slaves = [
            str(widget) for widget in app.course_tree.master.master.pack_slaves()
        ]
        self.assertEqual(len(slaves), 3)
        self.assertIn(str(app.course_table_frame), slaves)
        self.assertEqual(app.clear_button.winfo_manager(), "pack")

        # While hidden he neither redraws nor speaks.
        with patch.object(app, "_draw_assistant") as draw, patch.object(
            app, "_play_assistant_voice"
        ) as voice:
            app._update_assistant("ects")
            self.assertEqual(self.tip_key(), "ects")
            draw.assert_not_called()
            voice.assert_not_called()
        self.assertEqual(window.state(), "withdrawn")

        # Showing him again brings his own window back.
        app.deiconify()
        try:
            app.update()
            self.assertEqual(app._toggle_assistant(), "break")
            self.assertTrue(app._assistant_enabled)
            self.assertEqual(window.state(), "normal")
            self.assertTrue(window.winfo_ismapped())
            self.assertEqual(app.assistant_frame.winfo_manager(), "pack")
            self.assertEqual(
                app.assistant_toggle_button.cget("text"), "Hide Mr. Papers"
            )
            slaves = [
                str(widget)
                for widget in app.course_tree.master.master.pack_slaves()
            ]
            self.assertEqual(len(slaves), 3)  # title row, actions, table
            self.assertEqual(slaves[-1], str(app.course_table_frame))
            self.assertEqual(self.tip_key(), "greeting")
            self.assertTrue(app.assistant_canvas.find_withtag("assistant-text"))
        finally:
            app.withdraw()

    def test_hiding_assistant_leaves_the_course_table_size_unchanged(self) -> None:
        app = self.app
        app.withdraw()
        app.deiconify()
        try:
            app.geometry("1240x880")
            app.update()
            window = app._assistant_window
            self.assertEqual(window.state(), "normal")
            visible = app.course_table_frame.winfo_height()
            app.assistant_toggle_button.invoke()
            app.update()
            self.assertEqual(window.state(), "withdrawn")
            hidden = app.course_table_frame.winfo_height()
            self.assertEqual(hidden, visible)
            app.assistant_toggle_button.invoke()
            app.update()
            self.assertEqual(window.state(), "normal")
            self.assertEqual(app.course_table_frame.winfo_height(), visible)
        finally:
            app.withdraw()

    def test_assistant_toggle_is_saved_and_restored(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            session = os.path.join(folder, "session.json")
            first = GpaCalculatorApp(session_path=session)
            try:
                first.withdraw()
                # v3.14: Mr. Papers is hidden by default on a fresh session.
                self.assertFalse(first._assistant_enabled)
                self.assertEqual(first._assistant_window.state(), "withdrawn")
                self.assertEqual(
                    first.assistant_toggle_button.cget("text"),
                    "Show Mr. Papers",
                )
                self.assertIsNone(first._assistant_spoken_key)
                first.assistant_toggle_button.invoke()
                self.assertTrue(first._assistant_enabled)
                saved = load_session(session)
                self.assertIs(saved["assistant_enabled"], True)
            finally:
                first.destroy()

            second = GpaCalculatorApp(session_path=session)
            try:
                second.withdraw()
                self.assertTrue(second._assistant_enabled)
                self.assertEqual(
                    second.assistant_toggle_button.cget("text"),
                    "Hide Mr. Papers",
                )
                second.deiconify()
                second.update()
                self.assertEqual(second._assistant_window.state(), "normal")
                self.assertTrue(second._assistant_window.winfo_ismapped())
                second.assistant_toggle_button.invoke()
                self.assertFalse(second._assistant_enabled)
                saved = load_session(session)
                self.assertIs(saved["assistant_enabled"], False)
            finally:
                second.destroy()

            # Older sessions without the key also start with him hidden.
            with open(session, "w", encoding="utf-8") as handle:
                json.dump({"version": 2, "onboarded": True, "courses": []}, handle)
            third = GpaCalculatorApp(session_path=session)
            try:
                third.withdraw()
                self.assertFalse(third._assistant_enabled)
                self.assertEqual(third._assistant_window.state(), "withdrawn")
                third.assistant_toggle_button.invoke()
                self.assertTrue(third._assistant_enabled)
                third.deiconify()
                third.update()
                self.assertEqual(third._assistant_window.state(), "normal")
                self.assertEqual(third.assistant_frame.winfo_manager(), "pack")
            finally:
                third.destroy()

    def test_verdict_helpers_cover_bands_and_recorded_line(self) -> None:
        bands = (
            (4.00, "elite", True),
            (3.50, "elite", True),
            (3.49, "good", True),
            (3.00, "good", True),
            (2.99, "mid", False),
            (2.50, "mid", False),
            (2.49, "warn", False),
            (2.00, "warn", False),
            (1.99, "danger", False),
            (0.00, "danger", False),
        )
        for value, band, compliment in bands:
            with self.subTest(value=value):
                self.assertEqual(assistant_verdict_band(value), band)
                self.assertEqual(
                    assistant_verdict_is_compliment(band), compliment
                )

        key, pose, text = assistant_verdict(3.75, "GPA", 0)
        self.assertEqual(key, "verdict_elite")
        self.assertEqual(pose, ASSISTANT_POSE_THUMBS)
        self.assertEqual(text, ASSISTANT_VERDICT_TEMPLATES["elite"][0])
        key_again, _, text_again = assistant_verdict(3.75, "GPA", 3)
        self.assertEqual(key_again, "verdict_elite")
        self.assertEqual(text_again, text)  # same recorded line every time
        _, _, next_text = assistant_verdict(3.75, "GPA", 1)
        self.assertEqual(next_text, text)  # only one recorded line per band

        for band, value in (
            ("elite", 3.75),
            ("good", 3.25),
            ("mid", 2.75),
            ("warn", 2.25),
            ("danger", 1.25),
        ):
            # Each band has a single line, matching its recorded voice clip.
            self.assertEqual(len(ASSISTANT_VERDICT_TEMPLATES[band]), 1)
            for step in range(3):
                key, pose, text = assistant_verdict(value, "CGPA", step)
                self.assertEqual(key, f"verdict_{band}")
                self.assertEqual(
                    pose,
                    ASSISTANT_POSE_THUMBS
                    if assistant_verdict_is_compliment(band)
                    else ASSISTANT_POSE_SMUG,
                )
                self.assertEqual(text, ASSISTANT_VERDICT_TEMPLATES[band][0])
                self.assertNotIn("{metric}", text)
                self.assertNotIn("{value}", text)

    def test_live_verdict_roasts_and_compliments_every_band(self) -> None:
        app = self.app
        self.add_grade("Calculus", "AA", "4")
        self.assertEqual(self.tip_key(), "first_subject")

        self.reset_tip_pacing()
        self.add_grade("Lab", "FF", "8")  # 16 / 12 = 1.33
        # Input reactions do not auto-comment the GPA.
        self.assertEqual(self.tip_key(), "added")

        def show_live_verdict() -> None:
            for _ in range(len(ASSISTANT_TOUR) + 1):
                app._on_assistant_clicked()
                if app._assistant_tip.key.startswith("verdict_"):
                    return
            self.fail("clicking did not reach the live verdict")

        show_live_verdict()
        self.assertEqual(self.tip_key(), "verdict_danger")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_SMUG)
        self.assert_verdict("GPA", 1.33)

        def set_lab(grade: str, expected_key: str, expected: float) -> None:
            app.course_tree.selection_set("1")
            app._start_edit()
            app.grade_var.set(grade)
            app._add_course()
            show_live_verdict()
            self.assertEqual(self.tip_key(), expected_key)
            self.assert_verdict("GPA", expected)
            if expected_key in ("verdict_elite", "verdict_good"):
                self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
            else:
                self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_SMUG)

        set_lab("AA", "verdict_elite", 4.00)
        set_lab("BB", "verdict_good", 3.33)
        set_lab("CC", "verdict_mid", 2.67)
        set_lab("DD", "verdict_warn", 2.00)
        set_lab("FF", "verdict_danger", 1.33)

        # A 0-ECTS subject still gets its own warning instead of a verdict.
        app.course_tree.selection_set("1")
        app._start_edit()
        app.credits_var.set("0")
        app._add_course()
        self.assertEqual(self.tip_key(), "zero_ects")

    def test_cgpa_verdict_is_used_once_several_semesters_exist(self) -> None:
        app = self.app
        self.add_grade("Calculus", "AA", "4")
        self.assertEqual(app._new_semester(), "break")
        self.add_grade("Physics", "BB", "4")
        # "first_subject" was already said before the new semester.
        self.assertNotEqual(self.tip_key(), "first_subject")
        self.reset_tip_pacing()
        self.add_grade("Lab", "CC", "4")
        self.assertEqual(self.tip_key(), "added")
        self.assertFalse(self.tip_key().startswith("verdict_"))
        # A fresh contextual update may use the live CGPA verdict once.
        self.reset_tip_pacing()
        app._update_assistant()
        # (4*4 + 3*4 + 2*4) / 12 = 3.00 -> good, shown as CGPA not GPA.
        self.assertEqual(self.tip_key(), "verdict_good")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        expected = [
            template.format(metric="CGPA", value="3.00")
            for template in ASSISTANT_VERDICT_TEMPLATES["good"]
        ]
        self.assertIn(app._assistant_tip.text, expected)
        # The same automatic context never repeats that verdict.
        app._update_assistant()
        self.assertEqual(self.tip_key(), "verdict_good")

    def test_verdict_templates_fit_the_bubble_and_smug_pose_draws(self) -> None:
        app = self.app
        canvas = app.assistant_canvas
        for band, templates in ASSISTANT_VERDICT_TEMPLATES.items():
            pose = (
                ASSISTANT_POSE_THUMBS
                if assistant_verdict_is_compliment(band)
                else ASSISTANT_POSE_SMUG
            )
            for template in templates:
                for metric, value in (("GPA", "0.00"), ("CGPA", "4.00")):
                    text = template.format(metric=metric, value=value)
                    app._set_assistant_tip(
                        AssistantTip(f"verdict_{band}", pose, text)
                    )
                    wrap_width = (
                        app.px(ASSISTANT_WINDOW_WIDTH)
                        - 2 * app.px(6)
                        - 2 * app.px(12)
                    )
                    lines = app._wrap_assistant_text(text, wrap_width)
                    self.assertLessEqual(len(lines), 3)
                    bbox = canvas.bbox("all")
                    self.assertIsNotNone(bbox)
                    assert bbox is not None
                    self.assertGreaterEqual(bbox[0], 0)
                    self.assertGreaterEqual(bbox[1], 0)
                    self.assertLessEqual(bbox[2], app.px(ASSISTANT_WINDOW_WIDTH))
                    self.assertLessEqual(
                        bbox[3], app.px(ASSISTANT_CANVAS_HEIGHT)
                    )
                    bubble = canvas.bbox("assistant-bubble")
                    mascot = canvas.bbox("assistant-mascot")
                    assert bubble is not None and mascot is not None
                    self.assertLessEqual(bubble[3], mascot[1])
                    fills = self.canvas_fills("assistant-mascot")
                    self.assertIn(LIGHT_THEME.accent.upper(), fills)
                    if pose == ASSISTANT_POSE_SMUG:
                        self.assertIn(LIGHT_THEME.result_bar.upper(), fills)

    def test_import_into_empty_and_replacing_do_not_auto_comment_gpa(self) -> None:
        app = self.app
        with tempfile.TemporaryDirectory() as folder:
            first_path = os.path.join(folder, "first.csv")
            with open(first_path, "w", encoding="utf-8-sig", newline="") as handle:
                handle.write(
                    courses_to_csv(
                        [create_course_from_grade("Calculus", "AA", "4")]
                    )
                )
            with patch(
                "gpa_calculator.filedialog.askopenfilename",
                return_value=first_path,
            ):
                app._import_csv()
            self.assertEqual(self.tip_key(), "imported")
            self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

            second_path = os.path.join(folder, "second.csv")
            with open(second_path, "w", encoding="utf-8-sig", newline="") as handle:
                handle.write(
                    courses_to_csv(
                        [create_course_from_grade("Physics", "FF", "4")]
                    )
                )
            with patch(
                "gpa_calculator.filedialog.askopenfilename",
                return_value=second_path,
            ), patch("gpa_calculator.messagebox.askyesno", return_value=True):
                app._import_csv()
            # "imported" was already said; the replacement stays quiet and
            # never gets an automatic GPA verdict.
            self.assertEqual(self.tip_key(), "imported")
            self.assertFalse(self.tip_key().startswith("verdict_"))
            self.assertEqual(len(app.courses), 1)
            self.assertEqual(app._assistant_tip.key, self.tip_key())

    # -- the hidden spot ----------------------------------------------------

    def private_spot_center(self) -> tuple[float, float]:
        geometry = self.app._assistant_geometry
        self.assertIsNotNone(geometry)
        assert geometry is not None
        ox, oy, k = geometry
        x0, y0, x1, y1 = ASSISTANT_PRIVATE_SPOT
        return ox + (x0 + x1) / 2.0 * k, oy + (y0 + y1) / 2.0 * k

    def test_non_private_clicks_do_not_trigger_ouch(self) -> None:
        app = self.app
        geometry = app._assistant_geometry
        assert geometry is not None
        ox, oy, k = geometry
        for x, y in (
            (ox + 100 * k, oy + 60 * k),  # his face and cap
            (ox + 60 * k, oy + 170 * k),  # beside the spot, on his leg
            (ox + 300 * k, oy + 120 * k),  # the bubble
        ):
            app._on_assistant_clicked(types.SimpleNamespace(x=x, y=y))
            self.assertNotIn(self.tip_key(), ASSISTANT_PRIVATE_KEYS)
            self.assertNotIn("OUCH", app._assistant_tip.text)
        self.assertEqual(app._assistant_private_step, 0)

    def test_private_spot_pokes_say_ouch_and_dare_again(self) -> None:
        app = self.app
        cx, cy = self.private_spot_center()
        # Every OUCH line dares the user to do it again instead of warning.
        for key in ASSISTANT_PRIVATE_KEYS:
            text = ASSISTANT_TIPS[key].text
            self.assertIn("OUCH", text)
            lowered = text.lower()
            self.assertTrue(
                "again" in lowered or "dare" in lowered,
                text,
            )
            self.assertNotIn("warning", lowered)
            self.assertNotIn("clos", lowered)

        poke = types.SimpleNamespace(x=cx, y=cy)
        spoken: list[str] = []
        with patch.object(
            app, "_play_assistant_voice", side_effect=spoken.append
        ), patch.object(app, "after", return_value="close-job"):
            for key in ASSISTANT_PRIVATE_KEYS:
                self.assertEqual(app._on_assistant_clicked(poke), "break")
                self.assertEqual(self.tip_key(), key)
                self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_CROSS)
                self.assertEqual(app._assistant_override, key)
                self.assertIn("OUCH", app._assistant_tip.text)
                self.assertTrue(
                    app.assistant_canvas.find_withtag("assistant-text")
                )
        self.assertEqual(spoken, list(ASSISTANT_PRIVATE_KEYS))
        self.assertEqual(app._assistant_close_job, "close-job")
        self.assertGreater(
            assistant_voice_duration_ms("warning_3", asian=False), 2500
        )
        self.assertGreater(
            assistant_voice_duration_ms("warning_3", asian=True), 2500
        )
        app._assistant_close_job = None

    def test_private_spot_closes_after_last_warning(self) -> None:
        app = self.app
        cx, cy = self.private_spot_center()
        poke = types.SimpleNamespace(x=cx, y=cy)
        with patch.object(app, "after", return_value="close-job") as after_schedule, patch.object(
            app, "_on_close"
        ) as on_close:
            for key in ASSISTANT_PRIVATE_KEYS:
                self.assertEqual(app._on_assistant_clicked(poke), "break")
                self.assertEqual(self.tip_key(), key)
                on_close.assert_not_called()
            after_schedule.assert_called_once()
            delay, callback = after_schedule.call_args.args
            self.assertGreaterEqual(delay, 3000)
            self.assertEqual(callback, app._close_after_private_spot)
            self.assertEqual(app._assistant_close_job, "close-job")
            # Once the last warning clip has finished, the app closes.
            callback()
            on_close.assert_called_once()
            self.assertIsNone(app._assistant_close_job)

    def test_poke_during_close_countdown_closes_at_once(self) -> None:
        app = self.app
        cx, cy = self.private_spot_center()
        poke = types.SimpleNamespace(x=cx, y=cy)
        with patch.object(app, "after", return_value="close-job"), patch.object(
            app, "_on_close"
        ) as on_close:
            for _ in range(len(ASSISTANT_PRIVATE_KEYS)):
                app._on_assistant_clicked(poke)
            on_close.assert_not_called()
            self.assertEqual(app._assistant_close_job, "close-job")
            self.assertEqual(app._on_assistant_clicked(poke), "break")
            on_close.assert_called_once()
            self.assertIsNone(app._assistant_close_job)

    def test_repainting_keeps_the_ouch_line_and_step(self) -> None:
        app = self.app
        cx, cy = self.private_spot_center()
        poke = types.SimpleNamespace(x=cx, y=cy)
        with patch.object(app, "after", return_value="close-job"):
            for _ in range(len(ASSISTANT_PRIVATE_KEYS)):
                app._on_assistant_clicked(poke)
        self.assertEqual(self.tip_key(), ASSISTANT_PRIVATE_KEYS[-1])
        self.assertEqual(app._assistant_private_step, len(ASSISTANT_PRIVATE_KEYS))
        app._draw_assistant()
        self.assertEqual(self.tip_key(), ASSISTANT_PRIVATE_KEYS[-1])
        self.assertEqual(app._assistant_private_step, len(ASSISTANT_PRIVATE_KEYS))
        app._assistant_close_job = None

    def test_friendly_lines_match_the_recorded_script(self) -> None:
        self.assertIn("Yooooo", ASSISTANT_TIPS["greeting"].text)
        self.assertIn("Welcome back", ASSISTANT_TIPS["welcome_back"].text)
        self.assertIn("Yooooo", ASSISTANT_TIPS["welcome_done"].text)
        self.assertIn("Yooooo", ASSISTANT_TIPS["target_achieved"].text)
        elite = " ".join(ASSISTANT_VERDICT_TEMPLATES["elite"])
        self.assertIn("I bet you cheated so much to get this", elite)
        self.assertIn("Legendary... or rigged.", elite)
        self.assertNotIn("DAAYM", elite)
        warn = " ".join(ASSISTANT_VERDICT_TEMPLATES["warn"]).lower()
        self.assertIn("have to laugh on this", warn)
        danger = " ".join(ASSISTANT_VERDICT_TEMPLATES["danger"]).lower()
        self.assertIn("dont think you are even trying", danger)
        # All the rewritten lines stay short enough for the bubble (3 lines).
        wrap_width = (
            self.app.px(ASSISTANT_WINDOW_WIDTH)
            - 2 * self.app.px(6)
            - 2 * self.app.px(12)
        )
        for key, tip in ASSISTANT_TIPS.items():
            with self.subTest(key=key):
                lines = self.app._wrap_assistant_text(tip.text, wrap_width)
                self.assertLessEqual(len(lines), 3)

    def test_showing_mr_papers_greets_even_after_hiding_him(self) -> None:
        app = self.app
        app._session_path = "session.json"
        app._set_assistant_tip(ASSISTANT_TIPS["ects"])
        app.set_assistant_enabled(False, save=False)
        with patch.object(app, "_play_assistant_voice") as voice:
            app.set_assistant_enabled(True, save=False)
        self.assertEqual(self.tip_key(), "greeting")
        self.assertEqual(app._assistant_override, "greeting")
        voice.assert_called_once_with("greeting")
        # An empty automatic update keeps the greeting without repeating it;
        # the next real reaction replaces it with that action's own line.
        app._update_assistant()
        self.assertEqual(self.tip_key(), "greeting")
        self.assertEqual(app._assistant_override, "greeting")
        self.add_grade("Calculus", "BA", "4")
        self.assertEqual(self.tip_key(), "first_subject")
        self.assertEqual(app._assistant_override, "first_subject")
        self.assertNotIn(self.tip_key(), ("greeting", "ects"))

    def test_startup_chime_plays_once_and_defers_the_greeting(self) -> None:
        app = self.app
        with tempfile.TemporaryDirectory() as folder:
            chime = os.path.join(folder, "startup.wav")
            greeting = os.path.join(folder, "greeting.wav")
            for path in (chime, greeting):
                with open(path, "wb") as handle:
                    handle.write(b"RIFF")
            fake = types.SimpleNamespace(
                PlaySound=Mock(),
                SND_FILENAME=1,
                SND_ASYNC=2,
                SND_NODEFAULT=4,
                SND_PURGE=8,
            )
            with patch("gpa_calculator.sys.platform", "win32"), patch.dict(
                sys.modules, {"winsound": fake}
            ), patch(
                "gpa_calculator.startup_sound_path", return_value=chime
            ), patch(
                "gpa_calculator.assistant_voice_path", return_value=greeting
            ), patch.object(
                app, "_animations_enabled", return_value=True
            ):
                # Scripts and tests without a session path stay silent.
                app._on_window_mapped()
                fake.PlaySound.assert_not_called()
                self.assertFalse(app._startup_sound_played)

                app._session_path = "session.json"
                app._assistant_enabled = True
                app._assistant_voice_pending = "greeting"
                app._on_window_mapped()
                # The chime starts first; the greeting waits its turn.
                fake.PlaySound.assert_called_once_with(chime, 1 | 2 | 4)
                self.assertTrue(app._startup_sound_played)
                self.assertEqual(app._assistant_voice_pending, "greeting")
                self.assertIsNotNone(app._assistant_voice_job)

                # Mapping again does not replay the chime or reschedule.
                job = app._assistant_voice_job
                app._on_window_mapped()
                self.assertEqual(app._assistant_voice_job, job)
                self.assertEqual(fake.PlaySound.call_count, 1)

                # When the timer fires, the greeting plays and clears pending.
                app._cancel_pending_assistant_voice_job()
                app._play_deferred_assistant_voice("greeting")
                fake.PlaySound.assert_any_call(None, 8)
                fake.PlaySound.assert_any_call(greeting, 1 | 2 | 4)
                self.assertIsNone(app._assistant_voice_pending)

    def test_bundled_startup_chime_is_a_playable_wav(self) -> None:
        import wave

        path = startup_sound_path()
        self.assertTrue(os.path.exists(path), path)
        with wave.open(path, "rb") as clip:
            frames = clip.getnframes()
            rate = clip.getframerate()
            self.assertEqual(clip.getnchannels(), 1)
            self.assertEqual(clip.getsampwidth(), 2)
            self.assertGreater(rate, 0)
            self.assertGreaterEqual(frames / rate, 0.5)
            self.assertLessEqual(frames / rate, 1.5)
            self.assertEqual(
                startup_sound_duration_ms(), int(frames * 1000 / rate)
            )

    def test_bundled_voice_clips_cover_every_key(self) -> None:
        import wave

        expected = set(ASSISTANT_TIPS) | {ASSISTANT_STRICT_KEY}
        for asian in (False, True):
            for key in sorted(expected):
                with self.subTest(asian=asian, key=key):
                    path = assistant_voice_path(key, asian=asian)
                    self.assertTrue(os.path.exists(path), path)
                    with wave.open(path, "rb") as clip:
                        frames = clip.getnframes()
                        rate = clip.getframerate()
                        self.assertEqual(clip.getnchannels(), 1)
                        self.assertEqual(clip.getsampwidth(), 2)
                        self.assertGreater(rate, 0)
                        self.assertGreater(frames / rate, 1.5)

    def test_rounded_rect_points_stay_within_the_rectangle(self) -> None:
        points = rounded_rect_points(10, 20, 110, 80, 12, steps=4)
        xs = points[0::2]
        ys = points[1::2]
        self.assertEqual(len(xs), 4 * 5)
        self.assertAlmostEqual(min(xs), 10)
        self.assertAlmostEqual(max(xs), 110)
        self.assertAlmostEqual(min(ys), 20)
        self.assertAlmostEqual(max(ys), 80)
        # A radius larger than half the height is clamped instead of folding.
        flat = rounded_rect_points(0, 0, 40, 10, 50)
        self.assertTrue(all(-1e-9 <= value <= 40 + 1e-9 for value in flat[0::2]))
        self.assertTrue(all(-1e-9 <= value <= 10 + 1e-9 for value in flat[1::2]))


class AsianModeTests(unittest.TestCase):
    """The Asian Mode joke switch: Mandarin UI and a strict 4.00-only Mr. Papers."""

    def setUp(self) -> None:
        self._apps: list[GpaCalculatorApp] = []
        try:
            self.app = self._make_app()
        except tk.TclError as exc:  # pragma: no cover - only on display-less systems
            self.skipTest(f"Tkinter display is unavailable: {exc}")

    def _make_app(self, session_path: str | None = None) -> GpaCalculatorApp:
        app = GpaCalculatorApp(session_path=session_path)
        app.withdraw()
        if not app._assistant_enabled:
            app.set_assistant_enabled(True, save=False)
        self._apps.append(app)
        return app

    def tearDown(self) -> None:
        for app in getattr(self, "_apps", []):
            try:
                app.destroy()
            except tk.TclError:
                pass

    def add_grade(
        self, name: str, grade: str, credits: str, app: GpaCalculatorApp | None = None
    ) -> None:
        target = app or self.app
        if target.mode_var.get() != MODE_GRADE:
            target.mode_grade_button.invoke()
        target.name_var.set(name)
        target.grade_var.set(grade)
        target.credits_var.set(credits)
        target._add_course()

    # -- button placement and switching ------------------------------------

    def test_asian_mode_button_sits_at_the_bottom_right(self) -> None:
        app = self.app
        self.assertFalse(app._asian_mode)
        self.assertEqual(app.asian_mode_button.cget("text"), "Asian Mode")
        self.assertEqual(app.asian_mode_button.winfo_manager(), "pack")
        self.assertIs(app.asian_mode_button.master, app.assistant_footer)
        self.assertIs(app.assistant_footer.master, app.assistant_frame)
        self.assertEqual(str(app.asian_mode_button.pack_info()["side"]), "right")
        self.assertEqual(str(app.assistant_footer.pack_info()["side"]), "bottom")
        self.assertIn("Joke mode", app._asian_mode_tooltip.text)

        app.minsize(1, 1)
        app.deiconify()
        try:
            app.geometry("1050x800+40+40")
            for _ in range(4):
                app.update_idletasks()
                app.update()
            window = app._assistant_window
            self.assertEqual(window.state(), "normal")
            self.assertTrue(window.winfo_ismapped())
            window_right = window.winfo_rootx() + window.winfo_width()
            window_bottom = window.winfo_rooty() + window.winfo_height()
            button = app.asian_mode_button
            self.assertLessEqual(
                button.winfo_rootx() + button.winfo_width(), window_right + 1
            )
            self.assertLessEqual(
                button.winfo_rooty() + button.winfo_height(), window_bottom + 1
            )
            self.assertGreater(
                button.winfo_rootx(),
                window.winfo_rootx() + window.winfo_width() // 2,
            )
            self.assertGreater(
                button.winfo_rooty(),
                window.winfo_rooty() + window.winfo_height() // 2,
            )
        finally:
            app.withdraw()

    def test_switching_to_asian_mode_plays_ringtone_without_voice_clash(self) -> None:
        app = self.app
        app._session_path = "session.json"
        app._assistant_voice_pending = "ects"
        fake = types.SimpleNamespace(
            PlaySound=Mock(),
            SND_FILENAME=1,
            SND_ASYNC=2,
            SND_NODEFAULT=4,
            SND_PURGE=8,
        )
        ringtone = asian_mode_sound_path()
        with patch("gpa_calculator.sys.platform", "win32"), patch.dict(
            sys.modules, {"winsound": fake}
        ), patch.object(
            app, "_animations_enabled", return_value=True
        ), patch.object(app, "_play_assistant_voice") as voice:
            app.set_asian_mode(True, save=False)
            voice.assert_not_called()
            self.assertIsNone(app._assistant_voice_pending)
            fake.PlaySound.assert_any_call(None, 8)
            fake.PlaySound.assert_any_call(ringtone, 1 | 2 | 4)
            self.assertIsNotNone(app._asian_mode_greeting_job)

            # Switching back to English stops both the ringtone and the
            # pending greeting, silently.
            fake.PlaySound.reset_mock()
            app.set_asian_mode(False, save=False)
            voice.assert_not_called()
            self.assertIsNone(app._asian_mode_greeting_job)
            fake.PlaySound.assert_called_once_with(None, 8)

    def test_switching_to_asian_mode_greets_in_chinese_after_the_ringtone(
        self,
    ) -> None:
        app = self.app
        app._session_path = "session.json"
        app._startup_sound_played = True
        app._update_assistant("ects")
        scheduled: dict[str, object] = {}

        def fake_after(delay: int, callback: object) -> str:
            scheduled["delay"] = delay
            scheduled["callback"] = callback
            return "asian-greeting-job"

        fake = types.SimpleNamespace(
            PlaySound=Mock(),
            SND_FILENAME=1,
            SND_ASYNC=2,
            SND_NODEFAULT=4,
            SND_PURGE=8,
        )
        with patch("gpa_calculator.sys.platform", "win32"), patch.dict(
            sys.modules, {"winsound": fake}
        ), patch.object(
            app, "_animations_enabled", return_value=True
        ), patch.object(app, "after", side_effect=fake_after), patch.object(
            app, "_play_assistant_voice"
        ) as voice:
            app.set_asian_mode(True, save=False)
            self.assertEqual(app._asian_mode_greeting_job, "asian-greeting-job")
            self.assertGreaterEqual(
                scheduled["delay"],
                asian_mode_sound_duration_ms(),
            )
            # The ringtone starts alone; the greeting waits for it to end.
            voice.assert_not_called()
            fake.PlaySound.assert_any_call(
                asian_mode_sound_path(), 1 | 2 | 4
            )
            self.assertEqual(
                app._assistant_tip.text, ASSISTANT_TIPS_ZH["ects"]
            )

            callback = scheduled["callback"]
            self.assertTrue(callable(callback))
            callback()
            self.assertIsNone(app._asian_mode_greeting_job)
            self.assertEqual(app._assistant_override, "greeting")
            self.assertEqual(app._assistant_tip.key, "greeting")
            self.assertEqual(
                app._assistant_tip.text, ASSISTANT_TIPS_ZH["greeting"]
            )
            voice.assert_called_once_with("greeting")

    def test_asian_switch_greeting_plays_even_if_greeting_was_heard(self) -> None:
        app = self.app
        app._asian_mode = True
        app._assistant_enabled = True
        app._assistant_tip = ASSISTANT_TIPS["greeting"]
        app._assistant_spoken_key = "greeting"
        with patch.object(app, "_play_assistant_voice") as voice:
            app._greet_in_asian_mode()
        self.assertEqual(app._assistant_override, "greeting")
        self.assertEqual(app._assistant_tip.key, "greeting")
        self.assertEqual(app._assistant_tip.text, ASSISTANT_TIPS_ZH["greeting"])
        voice.assert_called_once_with("greeting")

    def test_bundled_asian_mode_ringtone_is_a_playable_wav(self) -> None:
        path = asian_mode_sound_path()
        self.assertTrue(os.path.exists(path), path)
        with wave.open(path, "rb") as clip:
            frames = clip.getnframes()
            rate = clip.getframerate()
            self.assertIn(clip.getnchannels(), (1, 2))
            self.assertEqual(clip.getsampwidth(), 2)
            self.assertGreater(rate, 0)
            self.assertGreater(frames / rate, 1.5)

    def test_toggle_translates_the_chrome_and_switches_back(self) -> None:
        app = self.app
        self.assertEqual(app.title(), f"{APP_NAME} {APP_VERSION}")
        self.assertEqual(app.credit_label.cget("text"), "Developed by Papers")
        self.assertEqual(app.assistant_toggle_button.cget("text"), "Hide Mr. Papers")
        self.assertEqual(
            app._assistant_canvas_tooltip.text,
            "Click Mr. Papers for another tip",
        )
        self.assertEqual(app.course_tree.heading("subject", "text"), "Subject")
        self.assertEqual(app.scale_tree.heading("grade", "text"), "Grade")
        self.assertEqual(app.semester_var.get(), "1st Semester")
        self.assertEqual(
            app._assistant_window.title(),
            f"{ASSISTANT_NAME} \u2014 GPA Assistant",
        )

        app.asian_mode_button.invoke()
        self.assertTrue(app._asian_mode)
        self.assertEqual(app.title(), f"{APP_NAME_ZH} {APP_VERSION}")
        self.assertEqual(app.credit_label.cget("text"), APP_CREDIT_ZH)
        self.assertEqual(app.asian_mode_button.cget("text"), "\u4e9a\u6d32\u6a21\u5f0f")
        self.assertIn("\u4e9a\u6d32\u6a21\u5f0f", app._asian_mode_tooltip.text)
        self.assertEqual(app.assistant_toggle_button.cget("text"), "\u9690\u85cf\u8bba\u6587\u5148\u751f")
        self.assertEqual(app.course_tree.heading("subject", "text"), "\u8bfe\u7a0b")
        self.assertEqual(app.scale_tree.heading("grade", "text"), "\u7b49\u7ea7")
        self.assertEqual(
            app._assistant_window.title(),
            f"{ASSISTANT_NAME_ZH} \u2014 \u7ee9\u70b9\u52a9\u624b",
        )
        self.assertIn("\u70b9\u51fb\u8bba\u6587\u5148\u751f", app._assistant_canvas_tooltip.text)
        self.assertEqual(app.count_label.cget("text"), "0 \u95e8\u8bfe\u7a0b")
        self.assertEqual(app.semester_var.get(), "\u7b2c1\u5b66\u671f")
        self.assertEqual(app.semester_combo.cget("values"), ("\u7b2c1\u5b66\u671f",))
        self.assertEqual(
            app._assistant_tip.key, "greeting"
        )
        self.assertEqual(
            app._assistant_tip.text, ASSISTANT_TIPS_ZH["greeting"]
        )
        self.assertTrue(app.assistant_canvas.find_withtag("assistant-asian"))

        app.asian_mode_button.invoke()
        self.assertFalse(app._asian_mode)
        self.assertEqual(app.title(), f"{APP_NAME} {APP_VERSION}")
        self.assertEqual(app.credit_label.cget("text"), "Developed by Papers")
        self.assertEqual(app.asian_mode_button.cget("text"), "Asian Mode")
        self.assertEqual(app.assistant_toggle_button.cget("text"), "Hide Mr. Papers")
        self.assertEqual(app.course_tree.heading("subject", "text"), "Subject")
        self.assertEqual(app.scale_tree.heading("grade", "text"), "Grade")
        self.assertEqual(
            app._assistant_window.title(),
            f"{ASSISTANT_NAME} \u2014 GPA Assistant",
        )
        self.assertEqual(app.count_label.cget("text"), "0 subjects")
        self.assertEqual(app.semester_var.get(), "1st Semester")
        self.assertEqual(app.semester_combo.cget("values"), ("1st Semester",))
        self.assertEqual(app._assistant_tip.text, ASSISTANT_TIPS["greeting"].text)
        self.assertFalse(app.assistant_canvas.find_withtag("assistant-asian"))

    def test_asian_mode_is_saved_and_restored(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            session = os.path.join(folder, "session.json")
            first = self._make_app(session)
            first._finish_welcome()
            first.asian_mode_button.invoke()
            saved = load_session(session)
            self.assertIs(saved["asian_mode"], True)
            self.assertEqual(saved["version"], 2)

            second = self._make_app(session)
            self.assertTrue(second._asian_mode)
            self.assertEqual(second.title(), f"{APP_NAME_ZH} {APP_VERSION}")
            self.assertEqual(second.asian_mode_button.cget("text"), "\u4e9a\u6d32\u6a21\u5f0f")
            self.assertEqual(second.count_label.cget("text"), "0 \u95e8\u8bfe\u7a0b")
            self.assertTrue(
                any("\u4e00" <= ch <= "\u9fff" for ch in second._assistant_tip.text)
            )
            second.asian_mode_button.invoke()
            self.assertIs(load_session(session)["asian_mode"], False)

            third = self._make_app(session)
            self.assertFalse(third._asian_mode)
            self.assertEqual(third.title(), f"{APP_NAME} {APP_VERSION}")
            self.assertEqual(third.count_label.cget("text"), "0 subjects")
            self.assertEqual(
                third._assistant_tip.text, ASSISTANT_TIPS["welcome_back"].text
            )

            # Sessions written before Asian Mode existed start in English.
            legacy = os.path.join(folder, "legacy.json")
            with open(legacy, "w", encoding="utf-8") as handle:
                json.dump({"version": 2, "onboarded": True, "courses": []}, handle)
            fourth = self._make_app(legacy)
            self.assertFalse(fourth._asian_mode)
            self.assertEqual(fourth.title(), f"{APP_NAME} {APP_VERSION}")

    def test_welcome_screen_translates_in_asian_mode(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            session = os.path.join(folder, "session.json")
            with open(session, "w", encoding="utf-8") as handle:
                json.dump(
                    {"version": 2, "onboarded": False, "asian_mode": True},
                    handle,
                )
            app = self._make_app(session)
            self.assertTrue(app._welcome_visible)
            texts = _collect_texts(app.welcome_frame)
            self.assertIn(APP_NAME_ZH, texts)
            self.assertIn(APP_CREDIT_ZH, texts)
            self.assertTrue(any(t.startswith("\u91cd\u8981\uff1a") for t in texts))
            self.assertTrue(any("\u7b2c1\u5b66\u671f" in t for t in texts))
            self.assertNotIn("Start with my 1st Semester", texts)
            app.asian_mode_button.invoke()
            self.assertFalse(app._asian_mode)
            texts = _collect_texts(app.welcome_frame)
            self.assertIn(APP_NAME, texts)
            self.assertIn(APP_CREDIT, texts)
            self.assertIn(ECTS_NOTICE_TEXT, texts)

    # -- pure translation helpers ------------------------------------------

    def test_localize_zh_covers_static_and_pattern_strings(self) -> None:
        self.assertEqual(localize_zh(""), "")
        self.assertEqual(localize_zh("Hide Mr. Papers"), "\u9690\u85cf\u8bba\u6587\u5148\u751f")
        self.assertEqual(localize_zh("Subject"), "\u8bfe\u7a0b")
        self.assertEqual(localize_zh("1st Semester"), "\u7b2c1\u5b66\u671f")
        self.assertEqual(localize_zh("12th Semester"), "\u7b2c12\u5b66\u671f")
        self.assertEqual(localize_zh("Fall 2026"), "Fall 2026")
        self.assertEqual(localize_zh("My Custom Course"), "My Custom Course")
        self.assertEqual(
            localize_zh("2 semesters \u00b7 60 ECTS \u00b7 CGPA 3.75"),
            "2 \u4e2a\u5b66\u671f \u00b7 60 ECTS \u00b7 \u7d2f\u8ba1\u7ee9\u70b9 3.75",
        )
        self.assertEqual(
            localize_zh("Predicted grade: AA (4.0)"),
            "\u9884\u6d4b\u7b49\u7ea7\uff1aAA\uff084.0\uff09",
        )
        self.assertEqual(
            localize_zh("Added!  Grade AA (4.0)  \u2022  ECTS 5"),
            "\u5df2\u6dfb\u52a0\uff01\u7b49\u7ea7 AA\uff084.0\uff09  \u2022  ECTS 5",
        )
        self.assertEqual(
            localize_zh("2 subjects"), "2 \u95e8\u8bfe\u7a0b"
        )
        self.assertEqual(
            localize_zh("Renamed semester to Fall 2026."),
            "\u5b66\u671f\u5df2\u91cd\u547d\u540d\u4e3a Fall 2026\u3002",
        )
        self.assertEqual(
            localize_zh("Row 3 needs a subject name."),
            "\u7b2c 3 \u884c\u9700\u8981\u8bfe\u7a0b\u540d\u79f0\u3002",
        )
        self.assertEqual(
            localize_zh("ECTS value cannot exceed 30 for one subject."),
            "\u4e00\u95e8\u8bfe\u7684 ECTS \u5b66\u5206\u4e0d\u80fd\u8d85\u8fc7 30\u3002",
        )
        self.assertEqual(
            localize_zh("Not a translated phrase"), "Not a translated phrase"
        )

    # -- Mr. Papers in Asian Mode ------------------------------------------

    def test_assistant_verdict_zh_refuses_anything_below_4(self) -> None:
        self.assertEqual(ASSISTANT_STRICT_KEY, "verdict_strict")
        self.assertIn(ASSISTANT_STRICT_KEY, ASSISTANT_TIPS_ZH)
        self.assertEqual(
            set(ASSISTANT_TIPS_ZH),
            set(ASSISTANT_TIPS) | {ASSISTANT_STRICT_KEY},
        )
        self.assertEqual(set(ASSISTANT_VERDICT_TEMPLATES_ZH), {"perfect", "strict"})
        for templates in ASSISTANT_VERDICT_TEMPLATES_ZH.values():
            self.assertEqual(len(templates), 3)
            self.assertEqual(len(set(templates)), 3)

        for value in (0.0, 1.25, 2.5, 3.0, 3.5, 3.99, 3.999):
            for step in range(3):
                with self.subTest(value=value, step=step):
                    key, pose, text = assistant_verdict_zh(value, "GPA", step)
                    self.assertEqual(key, ASSISTANT_STRICT_KEY)
                    self.assertEqual(pose, ASSISTANT_POSE_SMUG)
                    self.assertIn(f"{value:.2f}", text)
                    self.assertIn("\u7ee9\u70b9", text)
                    self.assertTrue(
                        any("\u4e00" <= ch <= "\u9fff" for ch in text)
                    )
                    _, _, cgpa_text = assistant_verdict_zh(value, "CGPA", step)
                    self.assertIn("\u7d2f\u8ba1\u7ee9\u70b9", cgpa_text)

        strict_texts = {
            assistant_verdict_zh(3.5, "GPA", step)[2] for step in range(3)
        }
        self.assertEqual(len(strict_texts), 3)

        for value in (4.0, 4.0001):
            for step in range(3):
                with self.subTest(value=value, step=step):
                    key, pose, text = assistant_verdict_zh(value, "GPA", step)
                    self.assertEqual(key, "verdict_elite")
                    self.assertEqual(pose, ASSISTANT_POSE_THUMBS)
                    self.assertIn("4.00", text)
                    self.assertIn("\u7ee9\u70b9", text)
                    _, _, cgpa_text = assistant_verdict_zh(value, "CGPA", step)
                    self.assertIn("\u7d2f\u8ba1\u7ee9\u70b9", cgpa_text)

        perfect_texts = {
            assistant_verdict_zh(4.0, "GPA", step)[2] for step in range(3)
        }
        self.assertEqual(len(perfect_texts), 3)

    def test_live_verdicts_follow_the_asian_rule_and_switch_back(self) -> None:
        app = self.app
        app.asian_mode_button.invoke()
        self.add_grade("Calculus", "AA", "5")
        self.assertEqual(app._assistant_tip.key, "first_subject")
        app._assistant_tip_countdown = 0
        self.add_grade("Physics", "AA", "5")  # 4.00
        # Course input reactions no longer auto-comment the GPA.
        self.assertEqual(app._assistant_tip.key, "added")
        self.assertFalse(app._assistant_tip.key.startswith("verdict_"))

        def show_live_verdict() -> None:
            for _ in range(len(ASSISTANT_TOUR) + 1):
                app._on_assistant_clicked()
                if app._assistant_tip_english.key.startswith("verdict_"):
                    return
            self.fail("clicking did not reach the live verdict")

        show_live_verdict()
        self.assertEqual(app._assistant_tip.key, "verdict_elite")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assertIn("4.00", app._assistant_tip.text)
        self.assertIn("\u7ee9\u70b9", app._assistant_tip.text)

        app.course_tree.selection_set("1")
        app._start_edit()
        app.grade_var.set("BB")
        app._assistant_tip_countdown = 0
        app._add_course()  # 3.50
        self.assertEqual(app._assistant_tip.key, "updated")
        self.assertFalse(app._assistant_tip.key.startswith("verdict_"))
        show_live_verdict()
        self.assertEqual(app._assistant_tip.key, ASSISTANT_STRICT_KEY)
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_SMUG)
        self.assertIn("3.50", app._assistant_tip.text)
        self.assertIn("\u7ee9\u70b9", app._assistant_tip.text)
        self.assertEqual(app._assistant_tip_english.metric, "GPA")
        self.assertAlmostEqual(app._assistant_tip_english.value, 3.50)
        self.assertEqual(app._assistant_tip_english.key, "verdict_elite")

        app._new_semester()
        self.add_grade("Chemistry", "AA", "5")
        self.add_grade("Biology", "AA", "5")  # CGPA 3.75
        self.assertFalse(app._assistant_tip.key.startswith("verdict_"))
        show_live_verdict()
        self.assertEqual(app._assistant_tip.key, ASSISTANT_STRICT_KEY)
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_SMUG)
        self.assertIn("\u7d2f\u8ba1\u7ee9\u70b9 3.75", app._assistant_tip.text)

        app.asian_mode_button.invoke()
        self.assertFalse(app._asian_mode)
        self.assertEqual(app._assistant_tip.key, "verdict_elite")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assertEqual(app._assistant_tip.metric, "CGPA")
        self.assertAlmostEqual(app._assistant_tip.value, 3.75)
        self.assertFalse(
            any("\u4e00" <= ch <= "\u9fff" for ch in app._assistant_tip.text)
        )

    def test_asian_private_spot_sequence_uses_chinese_lines(self) -> None:
        app = self.app
        app.asian_mode_button.invoke()
        geometry = app._assistant_geometry
        assert geometry is not None
        ox, oy, k = geometry
        x0, y0, x1, y1 = ASSISTANT_PRIVATE_SPOT
        poke = types.SimpleNamespace(
            x=ox + (x0 + x1) / 2.0 * k, y=oy + (y0 + y1) / 2.0 * k
        )
        with patch.object(app, "_play_assistant_voice"), patch.object(
            app, "after", return_value="close-job"
        ), patch.object(app, "_on_close") as on_close:
            for key in ASSISTANT_PRIVATE_KEYS:
                self.assertEqual(app._on_assistant_clicked(poke), "break")
                self.assertEqual(app._assistant_tip.key, key)
                self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_CROSS)
                self.assertEqual(app._assistant_tip.text, ASSISTANT_TIPS_ZH[key])
                self.assertTrue(
                    any("\u4e00" <= ch <= "\u9fff" for ch in app._assistant_tip.text)
                )
            on_close.assert_not_called()
            self.assertEqual(app._assistant_close_job, "close-job")
            # One more poke while the close countdown runs closes at once.
            self.assertEqual(
                app._on_assistant_clicked(poke), "break"
            )
            on_close.assert_called_once()
            self.assertIsNone(app._assistant_close_job)

    def test_assistant_tips_draw_inside_the_window_in_mandarin(self) -> None:
        app = self.app
        app.asian_mode_button.invoke()
        width, height = app._assistant_window_size()
        canvas = app.assistant_canvas
        wrap_width = (
            app.px(ASSISTANT_WINDOW_WIDTH)
            - 2 * app.px(6)
            - 2 * app.px(12)
        )
        for key, text in ASSISTANT_TIPS_ZH.items():
            if "{" in text:
                continue
            with self.subTest(tip=key):
                app._set_assistant_tip(AssistantTip(key, ASSISTANT_POSE_WAVE, text))
                app.update_idletasks()
                self.assertEqual(app._assistant_tip.text, text)
                lines = app._wrap_assistant_text(text, wrap_width)
                self.assertEqual(
                    "".join(word for line in lines for word, _ in line),
                    "".join(word for word, _ in app._assistant_tokens(text)),
                )
                self.assertLessEqual(len(lines), 3)
                bbox = canvas.bbox("all")
                self.assertIsNotNone(bbox)
                assert bbox is not None
                self.assertGreaterEqual(bbox[0], 0)
                self.assertGreaterEqual(bbox[1], 0)
                self.assertLessEqual(bbox[2], width)
                self.assertLessEqual(bbox[3], height)
                bubble = canvas.bbox("assistant-bubble")
                mascot = canvas.bbox("assistant-mascot")
                tail = canvas.bbox("assistant-tail")
                assert bubble is not None and mascot is not None and tail is not None
                self.assertLessEqual(bubble[3], mascot[1])
                self.assertGreaterEqual(tail[3], bubble[3] - 1)
                self.assertGreater(tail[1], bubble[1])
                self.assertTrue(canvas.find_withtag("assistant-asian"))

        # The gold lantern, big conical hat and long beard are Asian Mode only.
        app.asian_mode_button.invoke()
        app._set_assistant_tip(ASSISTANT_TIPS["greeting"])
        app.update_idletasks()
        self.assertFalse(canvas.find_withtag("assistant-asian"))

    def test_asian_mode_wears_a_big_conical_hat_and_long_beard(self) -> None:
        app = self.app
        canvas = app.assistant_canvas
        app._set_assistant_tip(ASSISTANT_TIPS["greeting"])
        app.asian_mode_button.invoke()
        app.update_idletasks()

        hat = canvas.bbox("assistant-asian-hat")
        beard = canvas.bbox("assistant-asian-beard")
        self.assertIsNotNone(hat)
        self.assertIsNotNone(beard)
        assert hat is not None and beard is not None
        # The triangular hat is very wide - most of the 320 px window.
        self.assertGreater(hat[2] - hat[0], app.px(ASSISTANT_WINDOW_WIDTH) * 0.6)
        # The pointed beard and drooping mustache reach well down his chest.
        self.assertGreater(beard[3] - beard[1], app.px(60))
        self.assertGreater(beard[3], hat[3] + app.px(60))
        # Glasses were removed; the hat, mustache and beard carry the look.
        self.assertFalse(canvas.find_withtag("assistant-asian-glasses"))
        self.assertTrue(canvas.find_withtag("assistant-asian"))
        self.assertEqual(canvas.bbox("all")[2] <= app.px(ASSISTANT_WINDOW_WIDTH), True)

        app.asian_mode_button.invoke()
        app.update_idletasks()
        self.assertFalse(canvas.find_withtag("assistant-asian-hat"))
        self.assertFalse(canvas.find_withtag("assistant-asian-beard"))

    # -- dynamic UI, dialogs and clipboard ---------------------------------

    def test_dynamic_ui_texts_translate_and_switch_back(self) -> None:
        app = self.app
        app.asian_mode_button.invoke()
        self.add_grade("Calculus", "AA", "5")
        self.assertEqual(app.count_label.cget("text"), "1 \u95e8\u8bfe\u7a0b")
        self.assertEqual(
            app.feedback_label.cget("text"),
            "\u5df2\u6dfb\u52a0\uff01\u7b49\u7ea7 AA\uff084.0\uff09  \u2022  ECTS A",
        )
        self.assertEqual(app.semester_summary_label.cget("text"), "1 \u4e2a\u5b66\u671f \u00b7 5 ECTS")
        self.assertEqual(
            app.input_label.cget("text"), localize_zh("Predicted grade")
        )
        self.assertIn("\u9884\u6d4b\u7b49\u7ea7", app.input_label.cget("text"))

        app.mode_score_button.invoke()
        self.assertEqual(
            app.input_label.cget("text"), localize_zh("Predicted score (0\u2013100)")
        )
        app.mode_grade_button.invoke()

        app.grade_var.set("BA")
        app.credits_var.set("3")
        preview = app.feedback_label.cget("text")
        self.assertIn("\u9884\u6d4b\u7b49\u7ea7\uff1aBA", preview)
        self.assertIn("\u9884\u8ba1\u7ee9\u70b9\uff1a", preview)

        app.course_tree.selection_set("0")
        app._start_edit()
        self.assertEqual(app.add_button.cget("text"), "\u4fdd\u5b58\u4fee\u6539")
        self.assertEqual(app.add_title_label.cget("text"), "\u7f16\u8f91\u8bfe\u7a0b")
        self.assertIn("\u6b63\u5728\u7f16\u8f91\u201cCalculus\u201d", app.feedback_label.cget("text"))
        app._cancel_edit()
        self.assertEqual(app.add_button.cget("text"), "\u6dfb\u52a0\u8bfe\u7a0b")
        self.assertEqual(app.add_title_label.cget("text"), "\u6dfb\u52a0\u8bfe\u7a0b")

        app.clipboard_clear()
        app._copy_summary()
        clipboard = app.clipboard_get()
        self.assertIn("1. Calculus", clipboard)
        self.assertIn("ECTS \u603b\u5b66\u5206\uff1a5", clipboard)
        self.assertIn("\u9884\u6d4b\u7ee9\u70b9\uff1a4.00 / 4.00", clipboard)
        self.assertEqual(
            app.feedback_label.cget("text"),
            localize_zh("Summary copied to the clipboard."),
        )

        app.target_tab_button.invoke()
        self.assertEqual(app.planner_note_label.cget("text"), "\u63d0\u524d\u89c4\u5212")
        app.target_gpa_var.set("3.50")
        app.target_remaining_ects_var.set("10")
        self.assertEqual(app.target_semester_status_label.cget("text"), "\u8fdb\u5c55\u987a\u5229")
        self.assertIn("\u5269\u4f59 10 ECTS", app.target_semester_plan_label.cget("text"))
        self.assertIn("3.50", app.target_semester_plan_label.cget("text"))
        app.target_gpa_var.set("4.5")
        app.target_remaining_ects_var.set("10")
        self.assertIn(
            "\u76ee\u6807\u7ee9\u70b9", app.target_plan_hint_label.cget("text")
        )
        self.assertEqual(app.target_semester_hero_label.cget("text"), "\u2014")

        app.scale_tab_button.invoke()
        self.assertEqual(app.planner_note_label.cget("text"), "4.00 = \u6700\u9ad8")

        # Switching back to English restores every dynamic label.
        app.asian_mode_button.invoke()
        self.assertEqual(app.count_label.cget("text"), "1 subject")
        self.assertEqual(
            app.semester_summary_label.cget("text"), "1 semester \u00b7 5 ECTS"
        )
        self.assertEqual(app.add_button.cget("text"), "Add subject")
        self.assertEqual(app.add_title_label.cget("text"), "Add a subject")
        self.assertEqual(app.feedback_label.cget("text"), "Summary copied to the clipboard.")
        self.assertEqual(app.planner_note_label.cget("text"), "4.00 = highest")
        self.assertEqual(app.input_label.cget("text"), "Predicted grade")

        app.target_tab_button.invoke()
        app.target_gpa_var.set("3.50")
        app.target_remaining_ects_var.set("10")
        english_status = app.target_semester_status_label.cget("text")
        english_plan = app.target_semester_plan_label.cget("text")
        english_note = app.planner_note_label.cget("text")
        self.assertEqual(english_note, "Plan ahead")
        self.assertEqual(english_status, "ON TRACK")
        self.assertIn("remaining 10 ects", english_plan.lower())
        app.asian_mode_button.invoke()
        self.assertEqual(app.target_semester_status_label.cget("text"), "\u8fdb\u5c55\u987a\u5229")
        self.assertIn("\u5269\u4f59 10 ECTS", app.target_semester_plan_label.cget("text"))
        self.assertEqual(app.planner_note_label.cget("text"), "\u63d0\u524d\u89c4\u5212")
        app.asian_mode_button.invoke()
        self.assertEqual(app.target_semester_status_label.cget("text"), english_status)
        self.assertEqual(app.target_semester_plan_label.cget("text"), english_plan)
        self.assertEqual(app.planner_note_label.cget("text"), english_note)

    def test_dialogs_and_csv_feedback_are_translated(self) -> None:
        app = self.app
        app.asian_mode_button.invoke()
        self.add_grade("Calculus", "AA", "5")

        with patch(
            "gpa_calculator.simpledialog.askstring", return_value="Spring 2027"
        ) as ask:
            app._rename_semester()
        self.assertEqual(
            ask.call_args.args, ("\u91cd\u547d\u540d\u5b66\u671f", "\u5b66\u671f\u540d\u79f0\uff1a")
        )
        self.assertEqual(
            app.feedback_label.cget("text"),
            localize_zh("Renamed semester to Spring 2027."),
        )
        with patch("gpa_calculator.simpledialog.askstring", return_value="   "):
            app._rename_semester()
        self.assertEqual(
            app.feedback_label.cget("text"), "\u5b66\u671f\u540d\u79f0\u4e0d\u80fd\u4e3a\u7a7a\u3002"
        )

        app._new_semester()
        self.assertEqual(app.semester_var.get(), "\u7b2c2\u5b66\u671f")
        self.assertEqual(
            app.semester_combo.cget("values"),
            ("Spring 2027", "\u7b2c2\u5b66\u671f"),
        )
        self.assertEqual(app.semesters[-1].name, "2nd Semester")
        self.assertEqual(
            app.feedback_label.cget("text"),
            "\u5df2\u5f00\u59cb\u7b2c2\u5b66\u671f\u3002\u5728\u4e0b\u9762\u6dfb\u52a0\u4f60\u7684\u7b2c\u4e00\u95e8\u8bfe\u7a0b\u3002",
        )
        self.add_grade("Physics", "BB", "4")

        app._assistant_tip_countdown = 0
        with patch("gpa_calculator.messagebox.askyesno", return_value=False) as ask:
            app._delete_semester()
        self.assertEqual(ask.call_args.args[0], "\u5220\u9664\u5b66\u671f")
        self.assertIn("\u786e\u5b9a\u5220\u9664\u201c\u7b2c2\u5b66\u671f\u201d\u53ca\u5176 1 \u95e8\u8bfe\u7a0b\u5417\uff1f", ask.call_args.args[1])
        self.assertIn("\u6b64\u64cd\u4f5c\u65e0\u6cd5\u64a4\u9500\u3002", ask.call_args.args[1])
        self.assertEqual(app._assistant_tip.key, "semester_delete_cancelled")

        with patch("gpa_calculator.messagebox.askyesno", return_value=True) as ask:
            app._delete_semester()
        self.assertEqual(app.semester_var.get(), "Spring 2027")
        self.assertEqual(
            app.feedback_label.cget("text"), "\u5df2\u5220\u9664 \u7b2c2\u5b66\u671f\u3002"
        )

        with patch("gpa_calculator.messagebox.askyesno", return_value=True) as ask:
            app._clear_all()
        self.assertEqual(ask.call_args.args[0], "\u6e05\u7a7a\u6240\u6709\u8bfe\u7a0b")
        self.assertEqual(
            ask.call_args.args[1],
            "\u786e\u5b9a\u4ece\u672c\u5b66\u671f\u5220\u9664\u5168\u90e8 1 \u95e8\u8bfe\u7a0b\u5417\uff1f",
        )
        self.assertIn("\u5df2\u6e05\u7a7a 1 \u95e8\u8bfe\u7a0b", app.feedback_label.cget("text"))
        self.assertEqual(app.count_label.cget("text"), "0 \u95e8\u8bfe\u7a0b")
        app._undo()
        self.assertIn("\u5df2\u64a4\u9500\uff1a1 \u95e8\u8bfe\u7a0b", app.feedback_label.cget("text"))
        self.assertEqual(app.count_label.cget("text"), "1 \u95e8\u8bfe\u7a0b")

        with tempfile.TemporaryDirectory() as folder:
            first_csv = os.path.join(folder, "export.csv")
            with patch(
                "gpa_calculator.filedialog.asksaveasfilename",
                return_value=first_csv,
            ) as dlg:
                app._export_csv()
            self.assertEqual(
                dlg.call_args.kwargs["title"],
                "\u5c06 Spring 2027 \u5bfc\u51fa\u4e3a CSV",
            )
            self.assertEqual(
                dlg.call_args.kwargs["filetypes"],
                [("CSV \u6587\u4ef6", "*.csv"), ("\u6240\u6709\u6587\u4ef6", "*.*")],
            )
            self.assertEqual(
                app.feedback_label.cget("text"),
                "\u5df2\u5bfc\u51fa 1 \u95e8\u8bfe\u7a0b\u5230 export.csv\u3002",
            )

            all_csv = os.path.join(folder, "all.csv")
            with patch(
                "gpa_calculator.filedialog.asksaveasfilename",
                return_value=all_csv,
            ) as dlg:
                app._export_all_csv()
            self.assertEqual(
                dlg.call_args.kwargs["title"], "\u5c06\u6240\u6709\u5b66\u671f\u5bfc\u51fa\u4e3a CSV"
            )
            self.assertIn("\u5df2\u5bfc\u51fa 1 \u4e2a\u5b66\u671f", app.feedback_label.cget("text"))
            self.assertIn("1 \u95e8\u8bfe\u7a0b", app.feedback_label.cget("text"))

            import_csv = os.path.join(folder, "import.csv")
            with open(import_csv, "w", encoding="utf-8-sig", newline="") as handle:
                handle.write(
                    courses_to_csv([create_course_from_grade("Biology", "BB", "4")])
                )
            with patch(
                "gpa_calculator.filedialog.askopenfilename",
                return_value=import_csv,
            ) as open_dlg, patch(
                "gpa_calculator.messagebox.askyesno", return_value=True
            ) as ask:
                app._import_csv()
            self.assertEqual(open_dlg.call_args.kwargs["title"], "\u5bfc\u5165 CSV")
            self.assertEqual(ask.call_args.args[0], "\u5bfc\u5165 CSV")
            self.assertIn(
                "\u786e\u5b9a\u7528 import.csv \u4e2d\u7684 1 \u95e8\u8bfe\u7a0b\u66ff\u6362",
                ask.call_args.args[1],
            )
            self.assertEqual(
                app.feedback_label.cget("text"),
                "\u5df2\u4ece import.csv \u5bfc\u5165 1 \u95e8\u8bfe\u7a0b\uff08\u66ff\u6362\u4e86 1 \u95e8\uff09\u3002",
            )
            self.assertEqual(app.courses[0].name, "Biology")

            bad_csv = os.path.join(folder, "bad.csv")
            with open(bad_csv, "w", encoding="utf-8", newline="") as handle:
                handle.write("not,a,valid\nheader\n")
            with patch(
                "gpa_calculator.filedialog.askopenfilename", return_value=bad_csv
            ):
                app._import_csv()
            feedback = app.feedback_label.cget("text")
            self.assertTrue(feedback.startswith("\u5bfc\u5165 bad.csv \u5931\u8d25\uff1a"))
            self.assertIn("CSV \u8868\u5934\u5fc5\u987b\u5305\u542b\u8bfe\u7a0b", feedback)

    def test_theme_switching_keeps_asian_mode_readable(self) -> None:
        app = self.app
        app.asian_mode_button.invoke()
        self.assertEqual(
            str(app.assistant_frame.cget("bg")).lower(), LIGHT_THEME.card.lower()
        )
        app.set_theme(THEME_DARK)
        self.assertEqual(app.title(), f"{APP_NAME_ZH} {APP_VERSION}")
        self.assertEqual(
            str(app._assistant_window.cget("bg")).lower(), DARK_THEME.bg.lower()
        )
        self.assertEqual(
            str(app.assistant_frame.cget("bg")).lower(), DARK_THEME.card.lower()
        )
        self.assertEqual(
            str(app.assistant_canvas.cget("bg")).lower(), DARK_THEME.card.lower()
        )
        self.assertTrue(app.assistant_canvas.find_withtag("assistant-asian"))
        app.set_theme(THEME_LIGHT)
        self.assertEqual(app.title(), f"{APP_NAME_ZH} {APP_VERSION}")
        self.assertEqual(
            str(app.assistant_frame.cget("bg")).lower(), LIGHT_THEME.card.lower()
        )
        self.assertTrue(app.assistant_canvas.find_withtag("assistant-asian"))
        app.asian_mode_button.invoke()
        self.assertEqual(app.title(), f"{APP_NAME} {APP_VERSION}")
        self.assertFalse(app.assistant_canvas.find_withtag("assistant-asian"))


class CgpaHistoryTests(unittest.TestCase):
    def test_cgpa_is_recorded_after_every_semester(self) -> None:
        semesters = [
            Semester("1st Semester", [create_course_from_grade("A", "AA", "5")]),
            Semester("2nd Semester", [create_course_from_grade("B", "BB", "5")]),
        ]
        history = cgpa_history(semesters)
        self.assertEqual(
            history,
            [
                CgpaPoint("1st Semester", 4.0, 4.0),
                CgpaPoint("2nd Semester", 3.0, 3.5),
            ],
        )

    def test_empty_and_ungraded_semesters_keep_the_running_cgpa(self) -> None:
        self.assertEqual(cgpa_history([]), [])
        semesters = [
            Semester("1st Semester", []),
            Semester("2nd Semester", [create_course_from_grade("A", "AA", "5")]),
            Semester("3rd Semester", [Course("Seminar", "AA", 0)]),
            Semester("4th Semester", []),
            Semester("5th Semester", [create_course_from_grade("C", "CC", "5")]),
        ]
        history = cgpa_history(semesters)
        self.assertEqual([point.gpa for point in history], [None, 4.0, None, None, 2.0])
        self.assertEqual(
            [point.cgpa for point in history], [None, 4.0, 4.0, 4.0, 3.0]
        )

    def test_no_graded_semesters_still_yields_no_cgpa(self) -> None:
        history = cgpa_history(
            [Semester("1st Semester", []), Semester("2nd Semester", [])]
        )
        self.assertEqual(len(history), 2)
        self.assertTrue(all(point.cgpa is None for point in history))

    def test_cgpa_credit_totals_matches_graded_courses(self) -> None:
        semesters = [
            Semester("1st Semester", [create_course_from_grade("A", "AA", "5")]),
            Semester("2nd Semester", []),
            Semester("3rd Semester", [create_course_from_grade("C", "CC", "5")]),
        ]
        credits, points = cgpa_credit_totals(semesters)
        self.assertEqual(credits, 10.0)
        self.assertEqual(points, 30.0)


class SemesterProjectionTests(unittest.TestCase):
    def test_split_remaining_ects_uses_typical_semesters(self) -> None:
        self.assertEqual(TYPICAL_ECTS_PER_SEMESTER, 30.0)
        self.assertEqual(split_remaining_ects(0), [])
        self.assertEqual(split_remaining_ects(12), [12.0])
        self.assertEqual(split_remaining_ects(30), [30.0])
        self.assertEqual(split_remaining_ects(60), [30.0, 30.0])
        self.assertEqual(split_remaining_ects(45), [30.0, 15.0])
        self.assertEqual(split_remaining_ects(60, per_semester=20), [20.0, 20.0, 20.0])
        self.assertEqual(sum(split_remaining_ects(75)), 75.0)

    def test_project_target_semesters_reaches_the_target(self) -> None:
        plan = plan_target_gpa(3.5, 15.0, 60.0, 60.0)
        projected = project_target_semesters(plan)
        self.assertEqual(len(projected), 2)
        self.assertAlmostEqual(projected[-1].cgpa, 3.5)
        self.assertEqual([item.number for item in projected], [1, 2])
        self.assertEqual([item.ects for item in projected], [30.0, 30.0])
        self.assertTrue(all(isinstance(item, ProjectedSemester) for item in projected))
        self.assertAlmostEqual(projected[0].required_average, plan.required)
        self.assertGreater(projected[0].cgpa, projected[1].cgpa)

    def test_project_target_semesters_skips_unreachable_or_nonpositive(self) -> None:
        self.assertEqual(project_target_semesters(plan_target_gpa(3.9, 15.0, 45.0, 12.0)), [])
        self.assertEqual(project_target_semesters(plan_target_gpa(4.0, 15.0, 60.0, 0.0)), [])
        self.assertEqual(project_target_semesters(plan_target_gpa(2.0, 15.0, 60.0, 0.0)), [])

    def test_describe_semester_plan_states_the_average_per_semester(self) -> None:
        single = plan_target_gpa(3.6, 15.0, 60.0, 12.0)
        self.assertEqual(
            describe_semester_plan(single),
            "Score a 3.10 average in your remaining 12 ECTS to reach 3.60.",
        )
        multiple = plan_target_gpa(3.5, 15.0, 60.0, 60.0)
        self.assertEqual(
            describe_semester_plan(multiple),
            "Score a 3.38 average in each of your next 2 semesters "
            "(60 ECTS left) to reach 3.50.",
        )
        self.assertEqual(
            describe_semester_plan(plan_target_gpa(4.0, 15.0, 60.0, 0.0)),
            "Target reached \u2014 your average is 4.00.",
        )
        self.assertIn(
            "Not reachable",
            describe_semester_plan(plan_target_gpa(3.9, 15.0, 45.0, 12.0)),
        )
        self.assertEqual(
            describe_semester_plan(plan_target_gpa(3.8, 15.0, 45.0, 0.0)),
            "You are at 3.00, 0.80 short of 3.80. Enter your remaining ECTS.",
        )
        self.assertEqual(
            describe_semester_plan(plan_target_gpa(2.0, 15.0, 60.0, 10.0)),
            "Target 2.00 is already secured \u2014 any grades will do.",
        )

    def test_describe_semester_plan_localizes_to_mandarin(self) -> None:
        multiple = plan_target_gpa(3.5, 15.0, 60.0, 60.0)
        self.assertEqual(
            localize_zh(describe_semester_plan(multiple)),
            "接下来 2 个学期（剩余 60 ECTS）每学期保持 3.38 的平均分，即可达到 3.50。",
        )
        single = plan_target_gpa(3.6, 15.0, 60.0, 12.0)
        self.assertEqual(
            localize_zh(describe_semester_plan(single)),
            "在剩余 12 ECTS 中保持 3.10 的平均分，即可达到 3.60。",
        )


class CgpaGraphWindowTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.app = GpaCalculatorApp()
        except tk.TclError as exc:  # pragma: no cover - only on display-less systems
            self.skipTest(f"Tkinter display is unavailable: {exc}")
        self.app.withdraw()

    def tearDown(self) -> None:
        if getattr(self, "app", None) is not None:
            try:
                self.app.destroy()
            except tk.TclError:
                pass

    def add_grade(self, name: str, grade: str, credits: str) -> None:
        if self.app.mode_var.get() != MODE_GRADE:
            self.app.mode_grade_button.invoke()
        self.app.name_var.set(name)
        self.app.grade_var.set(grade)
        self.app.credits_var.set(credits)
        self.app._add_course()

    def open_graph(self):
        self.app.cgpa_graph_button.invoke()
        window = self.app._cgpa_graph_window
        self.assertIsNotNone(window)
        window.withdraw()
        return window

    def test_graph_button_opens_a_separate_window_and_reuses_it(self) -> None:
        app = self.app
        self.assertEqual(app.cgpa_graph_button.cget("text"), "CGPA graph")
        app.cgpa_graph_button.invoke()
        window = app._cgpa_graph_window
        self.assertIsNotNone(window)
        self.assertIsInstance(window, tk.Toplevel)
        self.assertIsNot(window, app)
        self.assertTrue(window.winfo_exists())
        window.withdraw()
        self.assertEqual(window.title(), "CGPA graph")
        app.cgpa_graph_button.invoke()
        self.assertIs(app._cgpa_graph_window, window)

    def test_plot_shows_every_semester_and_a_dotted_projection(self) -> None:
        self.add_grade("Calculus", "AA", "5")
        self.app._new_semester()
        self.add_grade("Physics", "CC", "5")
        self.app.target_gpa_var.set("3.60")
        self.app.target_remaining_ects_var.set("10")
        window = self.open_graph()
        window._draw()
        canvas = window.canvas

        self.assertEqual(
            [point.cgpa for point in window._last_draw["points"]], [4.0, 3.0]
        )
        points = canvas.find_withtag("actual_point")
        self.assertEqual(len(points), 2)
        first = canvas.coords(points[0])
        second = canvas.coords(points[1])
        self.assertLess(first[0], second[0])
        self.assertLess(first[1], second[1])  # 4.00 sits higher than 3.00

        lines = canvas.find_withtag("projection_line")
        self.assertEqual(len(lines), 1)
        dash = str(canvas.itemcget(lines[0], "dash")).strip()
        self.assertTrue(dash, "projection line must be dotted/dashed")
        coords = canvas.coords(lines[0])
        self.assertEqual(len(coords), 4)
        x0, y0, x1, y1 = coords
        self.assertAlmostEqual(x0, (second[0] + second[2]) / 2.0)
        self.assertAlmostEqual(y0, (second[1] + second[3]) / 2.0)
        self.assertGreater(x1, x0)
        self.assertLess(y1, y0)  # 3.60 target is above the 3.00 CGPA
        target_line = canvas.find_withtag("target_line")
        self.assertEqual(len(target_line), 1)
        self.assertAlmostEqual(y1, canvas.coords(target_line[0])[1])
        self.assertEqual(len(canvas.find_withtag("projection_point")), 1)
        self.assertEqual(len(canvas.find_withtag("target_label")), 1)
        self.assertEqual(
            canvas.itemcget(canvas.find_withtag("target_label")[0], "text"),
            "Target 3.60",
        )
        self.assertIn("3.60", window._hint_label.cget("text"))

    def test_empty_history_shows_a_friendly_message(self) -> None:
        window = self.open_graph()
        window._draw()
        canvas = window.canvas
        self.assertEqual(len(canvas.find_withtag("empty_message")), 1)
        self.assertEqual(len(canvas.find_withtag("actual_point")), 0)
        self.assertEqual(len(canvas.find_withtag("projection_line")), 0)
        self.assertEqual(
            window._hint_label.cget("text"),
            "Set a desired CGPA to see the dotted projection.",
        )

    def test_invalid_or_missing_target_hides_the_projection(self) -> None:
        self.add_grade("Calculus", "AA", "5")
        self.app.target_gpa_var.set("9")
        window = self.open_graph()
        window._draw()
        canvas = window.canvas
        self.assertEqual(len(canvas.find_withtag("actual_point")), 1)
        self.assertEqual(len(canvas.find_withtag("projection_line")), 0)
        self.assertEqual(len(canvas.find_withtag("target_line")), 0)
        self.assertEqual(
            window._hint_label.cget("text"),
            "Target GPA must be between 0 and 4.",
        )
        self.assertEqual(
            str(window._hint_label.cget("fg")).lower(),
            LIGHT_THEME.danger_text.lower(),
        )

        self.app.target_gpa_var.set("")
        window._draw()
        self.assertEqual(len(canvas.find_withtag("projection_line")), 0)
        self.assertEqual(
            window._hint_label.cget("text"),
            "Set a desired CGPA to see the dotted projection.",
        )

    def test_desired_entry_updates_the_planner_and_projection(self) -> None:
        self.add_grade("Calculus", "AA", "5")
        window = self.open_graph()
        window.desired_var.set("3.75")
        window._apply_desired()
        self.assertEqual(self.app.target_gpa_var.get(), "3.75")
        window._draw()
        self.assertEqual(len(window.canvas.find_withtag("projection_line")), 1)

        window.desired_var.set("4.5")
        window._apply_desired()
        self.assertEqual(self.app.target_gpa_var.get(), "3.75")
        self.assertEqual(
            window._hint_label.cget("text"),
            "Target GPA must be between 0 and 4.",
        )
        self.assertEqual(len(window.canvas.find_withtag("projection_line")), 1)

        window.desired_var.set("")
        window._apply_desired()
        self.assertEqual(self.app.target_gpa_var.get(), "")
        window._draw()
        self.assertEqual(len(window.canvas.find_withtag("projection_line")), 0)

    def test_ects_left_box_and_30_ects_note(self) -> None:
        self.add_grade("Calculus", "AA", "5")
        self.app.target_gpa_var.set("3.50")
        self.app.target_remaining_ects_var.set("12")
        window = self.open_graph()
        self.assertEqual(window.remaining_var.get(), "12")
        self.assertEqual(window._remaining_label.cget("text"), "ECTS left")
        self.assertEqual(
            window._note_label.cget("text"), "Usually 30 ECTS per semester."
        )
        self.assertEqual(len(window.canvas.find_withtag("projection_line")), 1)

        window.desired_var.set("3.70")
        window.remaining_var.set("15")
        window._apply_desired()
        self.assertEqual(self.app.target_gpa_var.get(), "3.70")
        self.assertEqual(self.app.target_remaining_ects_var.get(), "15")
        window._draw()
        self.assertEqual(window._last_draw["target"], 3.70)
        self.assertEqual(window._last_draw["remaining"], 15.0)
        self.assertIn("15 ECTS", window._hint_label.cget("text"))
        projection_label = window.canvas.find_withtag("projection_label")[0]
        self.assertIn("15 ECTS", window.canvas.itemcget(projection_label, "text"))

        # Invalid ECTS leaves the planner values untouched and explains why.
        window.remaining_var.set("abc")
        window._apply_desired()
        self.assertEqual(self.app.target_gpa_var.get(), "3.70")
        self.assertEqual(self.app.target_remaining_ects_var.get(), "15")
        self.assertEqual(
            window._hint_label.cget("text"),
            "Remaining ECTS must be a number.",
        )

        # Planner edits still sync back into the graph window box.
        self.app.target_remaining_ects_var.set("20")
        self.assertEqual(window.remaining_var.get(), "20")

    def test_advice_and_projection_show_what_to_score_each_semester(self) -> None:
        self.add_grade("Calculus", "AA", "15")
        self.app.target_gpa_var.set("3.50")
        self.app.target_remaining_ects_var.set("60")
        window = self.open_graph()
        window._draw()
        self.assertEqual(
            window._advice_label.cget("text"),
            "Score a 3.38 average in each of your next 2 semesters "
            "(60 ECTS left) to reach 3.50.",
        )
        projected = window._last_draw["projected"]
        self.assertEqual(len(projected), 2)
        canvas = window.canvas
        self.assertEqual(len(canvas.find_withtag("projection_line")), 2)
        self.assertEqual(len(canvas.find_withtag("projection_point")), 2)
        labels = [
            canvas.itemcget(item, "text")
            for item in canvas.find_withtag("projection_label")
        ]
        self.assertEqual(labels, ["Semester +1\n30 ECTS", "Semester +2\n30 ECTS"])
        # Intermediate projected CGPA is labelled; the endpoint is on the target.
        self.assertEqual(
            canvas.itemcget(canvas.find_withtag("projection_value")[0], "text"),
            "3.58",
        )
        self.assertEqual(window._last_draw["target"], 3.50)
        self.assertEqual(
            str(window._advice_label.cget("fg")).lower(),
            LIGHT_THEME.accent_text.lower(),
        )

        self.app.asian_mode_button.invoke()
        self.assertEqual(
            window._advice_label.cget("text"),
            "接下来 2 个学期（剩余 60 ECTS）每学期保持 3.38 的平均分，即可达到 3.50。",
        )
        self.assertEqual(
            [
                window.canvas.itemcget(item, "text")
                for item in window.canvas.find_withtag("projection_label")
            ],
            ["学期 +1\n30 ECTS", "学期 +2\n30 ECTS"],
        )

    def test_unreachable_target_explains_without_future_points(self) -> None:
        self.add_grade("Calculus", "BB", "15")
        self.app.target_gpa_var.set("3.60")
        self.app.target_remaining_ects_var.set("12")
        window = self.open_graph()
        window._draw()
        self.assertEqual(window._last_draw["projected"], [])
        self.assertEqual(
            window._advice_label.cget("text"),
            "Not reachable in 12 ECTS \u2014 best possible is 3.44.",
        )
        self.assertEqual(
            str(window._advice_label.cget("fg")).lower(),
            LIGHT_THEME.danger_text.lower(),
        )
        self.assertEqual(len(window.canvas.find_withtag("projection_point")), 1)

    def test_graph_window_localizes_and_follows_theme_changes(self) -> None:
        self.add_grade("Calculus", "AA", "5")
        self.app.target_gpa_var.set("3.50")
        window = self.open_graph()
        self.assertEqual(window.title(), "CGPA graph")
        self.assertEqual(
            str(window.canvas.cget("bg")).lower(), LIGHT_THEME.card.lower()
        )

        self.app.asian_mode_button.invoke()
        self.assertEqual(window.title(), localize_zh("CGPA graph"))
        self.assertEqual(
            window.apply_button.cget("text"), localize_zh("Update projection")
        )
        self.assertEqual(
            window._desired_label.cget("text"),
            localize_zh("Desired final CGPA"),
        )
        self.assertEqual(
            window._remaining_label.cget("text"), localize_zh("ECTS left")
        )
        self.assertEqual(
            window._note_label.cget("text"),
            localize_zh("Usually 30 ECTS per semester."),
        )
        self.assertTrue(
            str(window._hint_label.cget("text")).startswith(
                localize_zh("Dotted projection toward your target:")
            )
        )

        self.app.set_theme(THEME_DARK)
        self.assertEqual(
            str(window.canvas.cget("bg")).lower(), DARK_THEME.card.lower()
        )
        self.assertEqual(
            str(window._title_label.cget("bg")).lower(), DARK_THEME.bg.lower()
        )

        self.app.set_theme(THEME_LIGHT)
        self.assertEqual(
            str(window.canvas.cget("bg")).lower(), LIGHT_THEME.card.lower()
        )
        self.app.asian_mode_button.invoke()
        self.assertEqual(window.title(), "CGPA graph")
        self.assertEqual(window.apply_button.cget("text"), "Update projection")

    def test_closing_the_graph_window_allows_reopening(self) -> None:
        window = self.open_graph()
        window._close()
        self.assertIsNone(self.app._cgpa_graph_window)
        reopened = self.open_graph()
        self.assertIsNot(reopened, window)
        self.assertTrue(reopened.winfo_exists())


class GpaRewardClipTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.app = GpaCalculatorApp()
        except tk.TclError as exc:  # pragma: no cover - only on display-less systems
            self.skipTest(f"Tkinter display is unavailable: {exc}")
        self.app.withdraw()
        self._anim_patch = patch.object(
            self.app, "_animations_enabled", return_value=True
        )
        self._anim_patch.start()

    def tearDown(self) -> None:
        self._anim_patch.stop()
        if getattr(self, "app", None) is not None:
            try:
                self.app.destroy()
            except tk.TclError:
                pass

    def add_grade(self, name: str, grade: str, credits: str) -> None:
        self.app.name_var.set(name)
        self.app.grade_var.set(grade)
        self.app.credits_var.set(credits)
        self.app._add_course()

    def add_strong_courses(self, count: int = 5) -> None:
        for index in range(count):
            self.add_grade(f"Subject {index}", "AA", "5")

    def finish_filling(self) -> None:
        """Simulate the quiet-pause timer running out after the last edit."""
        app = self.app
        app._cancel_cat_reward_idle()
        app._on_cat_reward_idle()

    def test_reward_frames_are_bundled_transparent_pngs(self) -> None:
        frames = cat_reward_frame_paths()
        self.assertEqual(len(frames), 209)
        self.assertTrue(all(os.path.exists(path) for path in frames))
        self.assertEqual(os.path.basename(frames[0]), "frame_000.png")
        self.assertEqual(os.path.basename(frames[-1]), "frame_208.png")
        photo = tk.PhotoImage(file=frames[0])
        self.assertEqual((photo.width(), photo.height()), (200, 310))
        self.assertEqual(self.app.assistant_canvas.find_withtag(CAT_REWARD_TAG), ())
        # The MP4's audio track was extracted alongside the frames.
        sound = cat_reward_sound_path()
        self.assertTrue(os.path.exists(sound))
        self.assertTrue(sound.endswith("cat_reward.wav"))
        with wave.open(sound, "rb") as clip:
            self.assertEqual(clip.getnchannels(), 2)
            self.assertGreaterEqual(clip.getnframes() / clip.getframerate(), 6.9)

    def test_clip_plays_only_when_semester_gpa_is_above_3_5(self) -> None:
        app = self.app
        # Four perfect subjects (GPA 4.00) are still not enough.
        for index in range(4):
            self.add_grade(f"Subject {index}", "AA", "5")
        self.assertFalse(app._cat_reward_playing)
        self.assertIsNone(app._cat_reward_idle_job)
        self.finish_filling()
        self.assertFalse(app._cat_reward_playing)
        self.assertEqual(app.assistant_canvas.find_withtag(CAT_REWARD_TAG), ())

        # The fifth subject brings the GPA to 3.90 with at least 5 subjects.
        self.add_grade("Subject 4", "BA", "5")
        # The clip waits until the user has stopped editing for a moment.
        self.assertFalse(app._cat_reward_playing)
        self.assertIsNotNone(app._cat_reward_idle_job)
        self.finish_filling()
        self.assertTrue(app._cat_reward_playing)
        self.assertIsNotNone(app._cat_reward_job)
        self.assertEqual(len(app._cat_reward_frames), 209)
        self.assertEqual(app._cat_reward_index, 0)
        canvas = app.assistant_canvas
        # The stick-man is removed while the cat takes his place.
        self.assertEqual(canvas.find_withtag("assistant-mascot"), ())
        self.assertEqual(canvas.find_withtag("assistant-asian"), ())
        items = canvas.find_withtag(CAT_REWARD_TAG)
        self.assertEqual(len(items), 1)
        photo = app._cat_reward_photo
        self.assertIsNotNone(photo)
        self.assertEqual((photo.width(), photo.height()), (200, 310))
        x, y = canvas.coords(items[0])
        self.assertAlmostEqual(x, 160.0)
        self.assertAlmostEqual(y, 330.0)

        # A lower grade brings the GPA below the threshold; no new clip starts.
        app._finish_cat_reward_clip()
        self.add_grade("Chemistry", "CC", "30")
        self.assertFalse(app._cat_reward_playing)
        self.assertIsNone(app._cat_reward_idle_job)

    def test_five_courses_at_exactly_3_5_do_not_play(self) -> None:
        app = self.app
        for index in range(5):
            self.add_grade(f"Subject {index}", "BA", "5")
        self.assertFalse(app._cat_reward_playing)
        self.assertIsNone(app._cat_reward_idle_job)
        self.finish_filling()
        self.assertFalse(app._cat_reward_playing)

    def test_clip_plays_once_per_semester_and_does_not_restart(
        self,
    ) -> None:
        app = self.app
        self.add_strong_courses()
        self.assertIsNotNone(app._cat_reward_idle_job)
        self.finish_filling()
        self.assertTrue(app._cat_reward_playing)
        first_job = app._cat_reward_job
        app._cat_reward_index = 4

        # Adding another subject while the clip is already playing neither
        # restarts it nor queues a second copy.
        self.add_grade("Physics", "AA", "5")
        self.assertTrue(app._cat_reward_playing)
        self.assertEqual(app._cat_reward_index, 4)
        self.assertEqual(app._cat_reward_job, first_job)
        self.assertIsNone(app._cat_reward_idle_job)
        self.assertEqual(
            len(app.assistant_canvas.find_withtag(CAT_REWARD_TAG)), 1
        )

        # Once a semester has had its clip, later edits and revisits stay quiet.
        app._finish_cat_reward_clip()
        self.assertIsNone(app._cat_reward_idle_job)
        self.finish_filling()
        self.assertFalse(app._cat_reward_playing)
        self.add_grade("Chemistry", "AA", "5")
        self.assertFalse(app._cat_reward_playing)
        self.assertIsNone(app._cat_reward_idle_job)

        # Another semester gets its own single clip.
        app._new_semester()
        self.add_strong_courses()
        self.assertIsNotNone(app._cat_reward_idle_job)
        self.finish_filling()
        self.assertTrue(app._cat_reward_playing)
        app._finish_cat_reward_clip()

        # Switching back and forth never replays an already rewarded semester.
        app._select_semester(0)
        self.assertIsNone(app._cat_reward_idle_job)
        self.finish_filling()
        self.assertFalse(app._cat_reward_playing)
        app._select_semester(1)
        self.assertIsNone(app._cat_reward_idle_job)
        self.finish_filling()
        self.assertFalse(app._cat_reward_playing)

    def test_typing_a_new_subject_keeps_the_reward_waiting(self) -> None:
        app = self.app
        self.add_strong_courses(4)
        self.assertFalse(app._cat_reward_playing)
        self.assertIsNone(app._cat_reward_idle_job)
        self.add_grade("Subject 4", "AA", "5")
        self.assertFalse(app._cat_reward_playing)
        self.assertIsNotNone(app._cat_reward_idle_job)

        # Starting the next subject cancels the pending quiet-pause clip.
        app.name_var.set("Physics")
        self.assertIsNone(app._cat_reward_idle_job)
        self.finish_filling()
        self.assertFalse(app._cat_reward_playing)

        # Clearing the form again lets the timer restart; then it plays once.
        app.name_var.set("")
        self.assertIsNotNone(app._cat_reward_idle_job)
        self.finish_filling()
        self.assertTrue(app._cat_reward_playing)

    def test_reward_rearms_after_gpa_drops_to_3_5_or_below(self) -> None:
        app = self.app
        self.add_strong_courses()
        self.finish_filling()
        self.assertTrue(app._cat_reward_playing)
        app._finish_cat_reward_clip()

        self.add_grade("Chemistry", "CC", "30")
        self.assertFalse(app._cat_reward_playing)
        self.assertFalse(app._cat_reward_semester_done(app._active_semester))
        app.course_tree.selection_set("5")
        app._remove_selected()
        self.assertFalse(app._cat_reward_playing)
        self.assertIsNotNone(app._cat_reward_idle_job)
        self.finish_filling()
        self.assertTrue(app._cat_reward_playing)

    def test_advancing_frames_and_finishing_cleans_up_the_overlay(self) -> None:
        app = self.app
        app._assistant_enabled = True
        self.add_strong_courses()
        self.finish_filling()
        self.assertTrue(app._cat_reward_playing)
        first_photo = app._cat_reward_photo
        app._cancel_cat_reward_job()
        app._advance_cat_reward_clip()
        self.assertEqual(app._cat_reward_index, 1)
        self.assertIsNot(app._cat_reward_photo, first_photo)
        self.assertEqual(
            len(app.assistant_canvas.find_withtag(CAT_REWARD_TAG)), 1
        )
        self.assertIsNotNone(app._cat_reward_job)

        app._cat_reward_index = len(app._cat_reward_frames) - 1
        app._cancel_cat_reward_job()
        app._advance_cat_reward_clip()
        self.assertFalse(app._cat_reward_playing)
        self.assertIsNone(app._cat_reward_job)
        self.assertIsNone(app._cat_reward_photo)
        self.assertEqual(app._cat_reward_frames, [])
        self.assertEqual(app.assistant_canvas.find_withtag(CAT_REWARD_TAG), ())
        # The character is still drawn underneath for when he is shown again.
        self.assertGreater(
            len(app.assistant_canvas.find_withtag("assistant-mascot")), 0
        )

    def test_only_the_clip_soundtrack_plays_while_it_is_on_screen(self) -> None:
        app = self.app
        calls: list[tuple[object, object]] = []

        def fake_play(sound: object, flags: object) -> None:
            calls.append((sound, flags))

        fake_winsound = types.SimpleNamespace(
            PlaySound=fake_play,
            SND_FILENAME=1,
            SND_ASYNC=2,
            SND_NODEFAULT=4,
            SND_PURGE=8,
        )
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            sys.modules, {"winsound": fake_winsound}
        ):
            app._session_path = os.path.join(folder, "session.json")
            app._startup_sound_played = True
            app._assistant_enabled = True
            app._assistant_spoken_key = None
            self.add_strong_courses()
            self.assertFalse(app._cat_reward_playing)
            self.finish_filling()
            self.assertTrue(app._cat_reward_playing)

            # The assistant clip was stopped, then the clip's own soundtrack
            # from the MP4 started playing.
            self.assertEqual(calls[-2], (None, fake_winsound.SND_PURGE))
            self.assertEqual(
                calls[-1],
                (
                    cat_reward_sound_path(),
                    fake_winsound.SND_FILENAME
                    | fake_winsound.SND_ASYNC
                    | fake_winsound.SND_NODEFAULT,
                ),
            )
            self.assertTrue(str(calls[-1][0]).endswith(".wav"))
            self.assertFalse(str(calls[-1][0]).endswith(".mp4"))

            # No other app sound may replace or interrupt the clip audio.
            calls.clear()
            app._play_sound_file(assistant_voice_path("greeting"))
            app._play_assistant_voice("greeting")
            app._play_asian_mode_sound()
            self.assertEqual(calls, [])
            self.assertEqual(app._assistant_voice_pending, None)

            # Once the clip ends its audio stops and normal sounds work again.
            app._finish_cat_reward_clip()
            self.assertFalse(app._cat_reward_playing)
            self.assertEqual(calls, [(None, fake_winsound.SND_PURGE)])
            calls.clear()
            app._play_sound_file(assistant_voice_path("greeting"))
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][0], assistant_voice_path("greeting"))

    def test_stickman_hidden_during_clip_and_returns_afterwards(self) -> None:
        app = self.app
        app._assistant_enabled = True
        self.add_strong_courses()
        self.finish_filling()
        canvas = app.assistant_canvas
        self.assertTrue(app._cat_reward_playing)
        self.assertEqual(canvas.find_withtag("assistant-mascot"), ())
        self.assertEqual(len(canvas.find_withtag(CAT_REWARD_TAG)), 1)
        # The speech bubble stays while the stick-man is away.
        self.assertGreater(len(canvas.find_withtag("assistant-bubble")), 0)

        # Clicking where the hidden stick-man used to be does nothing.
        tip_before = app._assistant_tip.key
        step_before = app._assistant_private_step
        app._on_assistant_clicked(None)
        self.assertEqual(app._assistant_tip.key, tip_before)
        self.assertEqual(app._assistant_private_step, step_before)

        app._finish_cat_reward_clip()
        self.assertFalse(app._cat_reward_playing)
        self.assertEqual(canvas.find_withtag(CAT_REWARD_TAG), ())
        self.assertGreater(len(canvas.find_withtag("assistant-mascot")), 0)
        # The cat is replaced by the stick-man, bubble and tail still drawn.
        self.assertEqual(len(canvas.find_withtag("assistant-bubble")), 1)
        self.assertGreater(len(canvas.find_withtag("assistant-tail")), 0)

        # Clicking works again once he is back.
        app._on_assistant_clicked(None)
        self.assertNotEqual(app._assistant_tip.key, tip_before)

    def test_withdrawn_window_and_startup_do_not_trigger_the_clip(self) -> None:
        app = self.app
        app._animations_enabled = lambda: False  # type: ignore[method-assign]
        self.add_strong_courses()
        self.assertFalse(app._cat_reward_playing)
        self.assertIsNone(app._cat_reward_idle_job)
        self.assertEqual(app.assistant_canvas.find_withtag(CAT_REWARD_TAG), ())

        # Even with animations on, nothing is queued before startup is ready.
        with patch.object(app, "_animations_enabled", return_value=True):
            app._cat_reward_ready = False
            app._refresh()
            self.assertFalse(app._cat_reward_playing)
            self.assertIsNone(app._cat_reward_idle_job)


if __name__ == "__main__":
    unittest.main()
