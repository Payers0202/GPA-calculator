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
    APP_NAME,
    APP_VERSION,
    ASSISTANT_CANVAS_HEIGHT,
    ASSISTANT_GOODBYE_DELAY_MS,
    ASSISTANT_NAME,
    ASSISTANT_POSE_CROSS,
    ASSISTANT_POSE_THINK,
    ASSISTANT_POSE_THUMBS,
    ASSISTANT_POSE_TIP,
    ASSISTANT_POSE_WAVE,
    ASSISTANT_PRIVATE_KEYS,
    ASSISTANT_PRIVATE_SPOT,
    ASSISTANT_TIPS,
    ASSISTANT_TOUR,
    CGPA_HINT_NO_GRADES,
    CGPA_HINT_NO_SEMESTER,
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
    THEMES,
    CatalogCourse,
    Course,
    GpaCalculatorApp,
    GpaResult,
    InputError,
    Semester,
    TargetPlan,
    Theme,
    assistant_voice_path,
    calculate_gpa,
    combine_semester_results,
    course_catalog_matches,
    courses_from_csv,
    courses_to_csv,
    create_course,
    create_course_from_grade,
    default_semester_name,
    default_session_path,
    describe_target_plan,
    describe_target_plan_tile,
    find_catalog_course,
    format_number,
    format_summary,
    get_grade_band,
    grade_for_score,
    load_course_catalog,
    load_session,
    next_default_semester_name,
    next_default_subject_name,
    normalise_semester_name,
    normalise_subject_name,
    parse_credits,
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
            # The table sits above the assistant, which sits above the buttons.
            self.assertLessEqual(
                app.course_tree.winfo_rooty() + app.course_tree.winfo_height(),
                app.assistant_canvas.winfo_rooty(),
                geometry,
            )
            self.assertLessEqual(
                app.assistant_canvas.winfo_rooty() + app.assistant_canvas.winfo_height(),
                app.clear_button.winfo_rooty(),
                geometry,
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
        self.assertEqual(app.title(), "GPA Calculator 3.11")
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
        self.assertEqual(len(texts), 16)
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

    def canvas_fills(self, tag: str) -> set[str]:
        canvas = self.app.assistant_canvas
        return {
            str(canvas.itemcget(item, "fill")).upper()
            for item in canvas.find_withtag(tag)
        }

    # -- placement and drawing ---------------------------------------------

    def test_assistant_sits_under_course_table_with_initial_greeting(self) -> None:
        app = self.app
        self.assertEqual(app.assistant_canvas.winfo_manager(), "pack")
        self.assertIs(app.assistant_frame.master, app.course_tree.master.master)
        # The action buttons and then the assistant strip are reserved from
        # the bottom of the card first; the course table is packed last and
        # takes whatever height is left, so the buttons never get clipped.
        actions = app.clear_button.master
        slaves = [str(widget) for widget in app.assistant_frame.master.pack_slaves()]
        self.assertEqual(len(slaves), 4)  # title row, actions, assistant, table
        self.assertEqual(str(actions.pack_info()["side"]), "bottom")
        self.assertEqual(str(app.assistant_frame.pack_info()["side"]), "bottom")
        self.assertEqual(str(app.course_tree.master.pack_info()["side"]), "top")
        self.assertEqual(slaves[-1], str(app.course_tree.master))
        self.assertLess(slaves.index(str(actions)), slaves.index(str(app.assistant_frame)))
        self.assertLess(
            slaves.index(str(app.assistant_frame)), slaves.index(str(app.course_tree.master))
        )
        self.assertEqual(
            int(app.assistant_canvas.cget("height")),
            app.px(ASSISTANT_CANVAS_HEIGHT),
        )

        self.assertEqual(self.tip_key(), "greeting")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_WAVE)
        self.assertIn("GPA assistant", app._assistant_tip.text)
        self.assertIn(ASSISTANT_NAME, app._assistant_tip.text)
        self.assertIn("first subject", app._assistant_tip.text)
        self.assertTrue(app.assistant_canvas.find_withtag("assistant-mascot"))
        self.assertEqual(
            len(app.assistant_canvas.find_withtag("assistant-bubble")), 1
        )
        self.assertTrue(app.assistant_canvas.find_withtag("assistant-text"))

    def test_canvas_draws_mascot_bubble_and_bold_tip_prefix(self) -> None:
        app, theme = self.app, LIGHT_THEME
        app._update_assistant("ects")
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
            self.assertIn(key, ASSISTANT_TIPS)
        for key, tip in ASSISTANT_TIPS.items():
            self.assertEqual(tip.key, key)
            with self.subTest(tip=key):
                # At the narrowest supported window the bubble text is about
                # 380 px wide; every tip must fit in at most three lines.
                lines = app._wrap_assistant_text(tip.text, app.px(380))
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
                    self.assertLessEqual(width, app.px(380))

                app._set_assistant_tip(tip)
                self.assertEqual(self.tip_key(), key)
                self.assertTrue(canvas.find_withtag("assistant-mascot"))
                self.assertTrue(canvas.find_withtag("assistant-text"))
                bbox = canvas.bbox("all")
                self.assertIsNotNone(bbox)
                assert bbox is not None
                self.assertGreaterEqual(bbox[0], 0)
                self.assertGreaterEqual(bbox[1], 0)
                self.assertLessEqual(bbox[2], app.px(500))
                self.assertLessEqual(bbox[3], app.px(ASSISTANT_CANVAS_HEIGHT))

    # -- contextual tips ----------------------------------------------------

    def test_after_first_subject_state_shows_ects_tip(self) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")
        self.assertEqual(self.tip_key(), "first_subject")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

        # Once the reaction passes, the steady-state tip is the ECTS reminder.
        app._update_assistant()
        self.assertEqual(self.tip_key(), "ects")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
        self.assertEqual(
            app._assistant_tip.text, f"Tip: {ECTS_NOTICE}"
        )

        self.add_grade("Physics", "AA", "3")
        self.assertEqual(self.tip_key(), "added")
        app._update_assistant()
        self.assertEqual(self.tip_key(), "ects")

    def test_zero_ects_added_gives_zero_ects_tip(self) -> None:
        app = self.app
        self.add_grade("Seminar", "AA", "0")
        self.assertEqual(self.tip_key(), "zero_ects")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THINK)
        self.assertIn("0 ECTS", app._assistant_tip.text)

        app._update_assistant()
        self.assertEqual(self.tip_key(), "zero_ects")

        # Adding a normal subject removes the warning from the steady state.
        self.add_grade("Calculus", "BA", "4")
        self.assertEqual(self.tip_key(), "added")
        app._update_assistant()
        self.assertEqual(self.tip_key(), "zero_ects")  # the 0-ECTS subject remains
        app.course_tree.selection_set("0")
        app._remove_selected()
        app._update_assistant()
        self.assertEqual(self.tip_key(), "ects")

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

        self.add_grade("Physics", "AA", "3")
        app._update_assistant()
        self.assertEqual(self.tip_key(), "cgpa")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assertIn("CGPA", app._assistant_tip.text)

        with patch("gpa_calculator.messagebox.askyesno", return_value=True):
            self.assertEqual(app._delete_semester(), "break")
        self.assertEqual(self.tip_key(), "semester_deleted")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
        app._update_assistant()
        self.assertEqual(self.tip_key(), "ects")

    def test_copy_and_export_react(self) -> None:
        app = self.app
        self.add_grade("Calculus", "BA", "4")

        with patch.object(app, "clipboard_clear"), patch.object(
            app, "clipboard_append"
        ), patch.object(app, "update_idletasks"):
            app._copy_summary()
        self.assertEqual(self.tip_key(), "copied")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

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
        self.add_grade("Physics", "AA", "3")
        app._update_assistant()
        self.assertEqual(self.tip_key(), "ects")

        app.course_tree.selection_set("0")
        app._start_edit()
        self.assertEqual(self.tip_key(), "editing")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
        app._cancel_edit()
        self.assertEqual(self.tip_key(), "edit_cancelled")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)

        app.course_tree.selection_set("0")
        app._start_edit()
        app.grade_var.set("AA")
        app._add_course()
        self.assertEqual(self.tip_key(), "updated")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

        app.course_tree.selection_set("0")
        app._remove_selected()
        self.assertEqual(self.tip_key(), "removed")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
        self.assertEqual(app._undo(), "break")
        self.assertEqual(self.tip_key(), "undo")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

        with patch("gpa_calculator.messagebox.askyesno", return_value=True):
            app._clear_all()
        self.assertEqual(self.tip_key(), "cleared")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
        self.assertEqual(app._undo(), "break")
        self.assertEqual(self.tip_key(), "undo")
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

        # Adding the picked course points at the subject for later fixes.
        app.name_var.set(cse.choice)
        app._on_course_chosen()
        self.assertEqual(self.tip_key(), "catalog_pick")
        app.grade_var.set("BB")
        app._add_course()
        self.assertEqual(self.tip_key(), "added_from_list")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assertIn("Double-click", app._assistant_tip.text)

        # A bare code finds the course and mentions changing its ECTS.
        other = next(course for course in app.course_catalog if course.code != cse.code)
        app.name_var.set(other.code)
        app.grade_var.set("BB")
        app._add_course()
        self.assertEqual(
            [c.name for c in app.courses], [cse.subject, cse.subject, other.subject]
        )
        self.assertEqual(app.courses[2].credits, other.ects)
        self.assertEqual(self.tip_key(), "code_added")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assertIn("ECTS", app._assistant_tip.text)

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

        # Correcting the ECTS in edit mode is celebrated.
        app.name_var.set("")
        app.grade_var.set("")
        app.credits_var.set("")
        app.course_tree.selection_set("0")
        app._start_edit()
        self.assertEqual(self.tip_key(), "editing")
        app.credits_var.set("6")
        app._add_course()
        self.assertEqual(self.tip_key(), "ects_edited")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assertEqual(app.courses[0].credits, 6.0)

        # Setting it to 0 brings the 0-ECTS reminder; raising a 0-ECTS
        # subject above 0 confirms it counts again.
        app.course_tree.selection_set("0")
        app._start_edit()
        app.credits_var.set("0")
        app._add_course()
        self.assertEqual(self.tip_key(), "zero_ects")
        app.course_tree.selection_set("0")
        app._start_edit()
        app.credits_var.set("3")
        app._add_course()
        self.assertEqual(self.tip_key(), "ects_fixed")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)
        self.assertEqual(app.courses[0].credits, 3.0)

    def test_mode_rename_delete_cancel_undo_and_empty_copy_tips(self) -> None:
        app = self.app
        app.mode_score_button.invoke()
        self.assertEqual(self.tip_key(), "score_mode")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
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
        with patch("gpa_calculator.messagebox.askyesno", return_value=False):
            app._clear_all()
        self.assertEqual(self.tip_key(), "clear_cancelled")
        self.assertEqual(len(app.courses), 1)

        with patch("gpa_calculator.simpledialog.askstring", return_value="Fall 2026"):
            app._rename_semester()
        self.assertEqual(self.tip_key(), "semester_renamed")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_WAVE)

        app._new_semester()
        self.add_grade("Physics", "AA", "3")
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
        app._remove_selected()
        self.assertEqual(self.tip_key(), "removed_multiple")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)
        self.assertEqual([c.name for c in app.courses], ["C"])

        self.assertEqual(app._undo(), "break")
        self.assertEqual(self.tip_key(), "undo")
        app.update()
        app.course_tree.selection_set(("0", "1"))
        app.update()
        app._remove_selected()
        app.update()
        app.course_tree.selection_set("0")
        app.update()
        app._remove_selected()
        self.assertEqual(app.courses, [])
        self.assertEqual(self.tip_key(), "removed_last")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_WAVE)

    # -- target planner -----------------------------------------------------

    def test_target_planner_tips_follow_the_plan(self) -> None:
        app = self.app
        # One 10-ECTS subject with CC (2.0): 20 quality points.
        self.add_grade("Calculus", "CC", "10")
        app.target_tab_button.invoke()
        self.assertEqual(self.tip_key(), "target_tab")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_TIP)

        app.target_gpa_var.set("3.5")  # no remaining ECTS yet: 0.30 short
        self.assertEqual(self.tip_key(), "target_not_enough")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THINK)

        app.target_remaining_ects_var.set("10")  # would need 5.00
        self.assertEqual(self.tip_key(), "target_impossible")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THINK)

        app.target_remaining_ects_var.set("30")  # needs exactly 4.00
        self.assertEqual(self.tip_key(), "target_reachable")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

        app.target_gpa_var.set("0.5")  # 0.5 x 40 = 20 points: already secured
        self.assertEqual(self.tip_key(), "target_secured")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

        app.target_gpa_var.set("2.0")
        app.target_remaining_ects_var.set("0")  # 20 / 10 = 2.00 reached
        self.assertEqual(self.tip_key(), "target_achieved")
        self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_THUMBS)

        app.target_gpa_var.set("")
        self.assertEqual(self.tip_key(), "target_tab")
        app.target_remaining_ects_var.set("")
        self.assertIsNone(app._assistant_plan)

        # An invalid target resets the plan, so the generic target tip returns.
        app.target_gpa_var.set("9")
        self.assertIsNone(app._assistant_plan)
        self.assertEqual(self.tip_key(), "target_tab")
        self.assertIn("between 0 and 4", app.target_plan_hint_label.cget("text"))

    def test_target_tips_need_the_target_tab_and_fall_back_to_state(self) -> None:
        app = self.app
        self.add_grade("Calculus", "CC", "10")
        app.target_gpa_var.set("3.5")
        app.target_remaining_ects_var.set("30")
        # Just typing in the (hidden) planner fields does not replace the tip
        # while the Grading scale tab is showing.
        app._update_assistant()
        self.assertEqual(self.tip_key(), "ects")

        app.target_tab_button.invoke()
        self.assertEqual(self.tip_key(), "target_reachable")
        app.scale_tab_button.invoke()
        self.assertEqual(self.tip_key(), "ects")

        # With a second semester the scale tab celebrates the CGPA, while the
        # Target GPA tab keeps talking about the live plan.
        app._new_semester()
        self.add_grade("Physics", "AA", "10")
        app.scale_tab_button.invoke()
        self.assertEqual(self.tip_key(), "cgpa")
        app.target_tab_button.invoke()
        self.assertEqual(self.tip_key(), "target_reachable")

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
        app._update_assistant("ects")
        first = canvas.find_withtag("assistant-text")[0]
        self.assertEqual(canvas.itemcget(first, "text"), "Tip:")
        self.assertEqual(
            str(canvas.itemcget(first, "fill")).upper(),
            DARK_THEME.accent_text.upper(),
        )
        app.theme_light_button.invoke()
        self.assertEqual(self.tip_key(), "ects")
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
            ["ects", "edit_hint", "cgpa", "greeting", "ects"],
        )

        # After a reaction tip, clicking starts the tour from the first tip
        # and the next real change returns to the contextual tip.
        self.add_grade("Calculus", "BA", "4")
        self.assertEqual(self.tip_key(), "first_subject")
        app._on_assistant_clicked()
        self.assertEqual(self.tip_key(), "ects")
        app._update_assistant()
        self.assertEqual(self.tip_key(), "ects")
        self.assertIsNone(app._assistant_override)

    def test_voice_clip_hook_uses_tip_keys(self) -> None:
        paths = {key: assistant_voice_path(key) for key in ASSISTANT_TIPS}
        self.assertEqual(len(set(paths.values())), len(ASSISTANT_TIPS))
        for key, path in paths.items():
            self.assertEqual(os.path.basename(path), f"{key}.wav")
            self.assertEqual(
                os.path.basename(os.path.dirname(path)), "voice"
            )
            self.assertEqual(
                os.path.basename(os.path.dirname(os.path.dirname(path))), "assets"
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
            with patch("gpa_calculator.sys.platform", "win32"), patch.dict(
                sys.modules, {"winsound": fake}
            ), patch(
                "gpa_calculator.assistant_voice_path", return_value=wav
            ), patch.object(
                self.app, "_animations_enabled", return_value=True
            ):
                self.app._session_path = "session.json"
                self.app._play_assistant_voice("ects")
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

                # Once mapped and visible, the pending clip plays.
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

    def test_voice_plays_only_when_the_tip_key_changes(self) -> None:
        app = self.app
        app._session_path = "session.json"
        spoken: list[str] = []
        with patch.object(
            app, "_play_assistant_voice", side_effect=spoken.append
        ):
            app._update_assistant("ects")
            app._update_assistant("ects")  # same tip again: silent
            app._draw_assistant()  # a repaint is silent too
            app._update_assistant("copied")
            app._update_assistant()  # no courses: contextual greeting
            app._update_assistant("copied")
            app._on_assistant_clicked()  # starts the tour at "ects"
        self.assertEqual(
            spoken, ["ects", "copied", "greeting", "copied", "ects"]
        )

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
                # Start as if the window were not on screen yet.
                app = GpaCalculatorApp(
                    session_path=os.path.join(folder, "session.json")
                )
                try:
                    # The first paint asked for the greeting clip; the hidden
                    # window remembers it instead of playing it.
                    self.assertEqual(app._assistant_spoken_key, "greeting")
                    self.assertEqual(app._assistant_voice_pending, "greeting")
                    fake.PlaySound.assert_not_called()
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
                self.assertIn(ASSISTANT_NAME, app._assistant_tip.text)
            finally:
                app.destroy()

    # -- the hidden spot ----------------------------------------------------

    def private_spot_center(self) -> tuple[float, float]:
        geometry = self.app._assistant_geometry
        self.assertIsNotNone(geometry)
        assert geometry is not None
        ox, oy, k = geometry
        x0, y0, x1, y1 = ASSISTANT_PRIVATE_SPOT
        return ox + (x0 + x1) / 2.0 * k, oy + (y0 + y1) / 2.0 * k

    def test_private_spot_pokes_warn_then_schedule_close(self) -> None:
        app = self.app
        cx, cy = self.private_spot_center()

        # Clicks on the rest of the mascot or on the bubble stay harmless
        # and just cycle the general tips.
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
            self.assertIsNone(app._assistant_close_job)
        self.assertEqual(app._assistant_private_step, 0)

        # Every poke on the spot moves one step down the warning list.
        poke = types.SimpleNamespace(x=cx, y=cy)
        spoken: list[str] = []
        with patch.object(
            app, "_play_assistant_voice", side_effect=spoken.append
        ):
            for index, key in enumerate(ASSISTANT_PRIVATE_KEYS):
                self.assertEqual(app._on_assistant_clicked(poke), "break")
                self.assertEqual(self.tip_key(), key)
                self.assertEqual(app._assistant_tip.pose, ASSISTANT_POSE_CROSS)
                self.assertEqual(app._assistant_override, key)
                self.assertTrue(
                    app.assistant_canvas.find_withtag("assistant-text")
                )
                if index < len(ASSISTANT_PRIVATE_KEYS) - 1:
                    self.assertIsNone(app._assistant_close_job)
                else:
                    self.assertIsNotNone(app._assistant_close_job)
        self.assertEqual(spoken, list(ASSISTANT_PRIVATE_KEYS))

        # Repainting the same warning (a theme switch, say) does not restart
        # or speed up the countdown.
        app._draw_assistant()
        self.assertEqual(self.tip_key(), ASSISTANT_PRIVATE_KEYS[-1])
        self.assertEqual(app._assistant_private_step, len(ASSISTANT_PRIVATE_KEYS))

    def test_another_poke_during_goodbye_closes_immediately(self) -> None:
        app = self.app
        cx, cy = self.private_spot_center()
        poke = types.SimpleNamespace(x=cx, y=cy)
        with patch.object(app, "_on_close") as on_close:
            for _ in ASSISTANT_PRIVATE_KEYS:
                app._on_assistant_clicked(poke)
            on_close.assert_not_called()
            self.assertEqual(app._on_assistant_clicked(poke), "break")
        on_close.assert_called_once_with()

    def test_last_warning_closes_the_app_after_the_delay(self) -> None:
        app = self.app
        cx, cy = self.private_spot_center()
        poke = types.SimpleNamespace(x=cx, y=cy)
        missing = os.path.join(tempfile.gettempdir(), "no_such_clip.wav")
        with patch(
            "gpa_calculator.ASSISTANT_GOODBYE_DELAY_MS", 80
        ), patch(
            "gpa_calculator.assistant_voice_path", return_value=missing
        ), patch.object(app, "_on_close") as on_close:
            for _ in ASSISTANT_PRIVATE_KEYS:
                app._on_assistant_clicked(poke)
            self.assertIsNotNone(app._assistant_close_job)
            on_close.assert_not_called()
            deadline = time.time() + 2.0
            while time.time() < deadline and not on_close.called:
                app.update()
                time.sleep(0.01)
        on_close.assert_called_once_with()
        self.assertIsNone(app._assistant_close_job)

    def test_goodbye_delay_follows_the_warning_three_clip(self) -> None:
        app = self.app

        def write_clip(path: str, frames: int) -> None:
            with wave.open(path, "wb") as clip:
                clip.setnchannels(1)
                clip.setsampwidth(2)
                clip.setframerate(1000)
                clip.writeframes(b"\x00\x00" * frames)

        with tempfile.TemporaryDirectory() as folder:
            wav = os.path.join(folder, "warning_3.wav")
            write_clip(wav, 6000)  # 6 seconds
            with patch("gpa_calculator.assistant_voice_path", return_value=wav):
                self.assertEqual(app._assistant_voice_duration_ms("warning_3"), 6000)
                self.assertEqual(app._goodbye_delay_ms(), 6000 + 500)

            with patch(
                "gpa_calculator.assistant_voice_path",
                return_value=os.path.join(folder, "missing.wav"),
            ):
                self.assertIsNone(app._assistant_voice_duration_ms("warning_3"))
                self.assertEqual(
                    app._goodbye_delay_ms(), ASSISTANT_GOODBYE_DELAY_MS
                )

            # A very short clip still leaves time to read the bubble.
            write_clip(wav, 300)
            with patch("gpa_calculator.assistant_voice_path", return_value=wav):
                self.assertEqual(app._goodbye_delay_ms(), 2500)

            # A corrupt file falls back to the default instead of crashing.
            with open(wav, "wb") as handle:
                handle.write(b"not a wave file")
            with patch("gpa_calculator.assistant_voice_path", return_value=wav):
                self.assertIsNone(app._assistant_voice_duration_ms("warning_3"))
                self.assertEqual(
                    app._goodbye_delay_ms(), ASSISTANT_GOODBYE_DELAY_MS
                )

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


if __name__ == "__main__":
    unittest.main()
