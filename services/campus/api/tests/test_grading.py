from decimal import Decimal

import pytest

from app import grading

BANDS = grading.check_bands([{"min": 0, "grade": "F", "points": 0, "pass": False}, {"min": 70, "grade": "A", "points": 4},
                             {"min": 50, "grade": "C", "points": 2}])


def test_bands_sorted_and_checked():
    assert [b["grade"] for b in BANDS] == ["A", "C", "F"]
    for bad, code in [([], "bands_count"), ([{"min": 10, "grade": "P"}], "band_from_zero"),
                      ([{"min": 0, "grade": "A"}, {"min": 0, "grade": "B"}], "band_twice"),
                      ([{"min": 0, "grade": "A"}, {"min": 50, "grade": "A"}], "grade_twice"),
                      ([{"min": 120, "grade": "A"}], "band_invalid"), ([{"grade": "A"}], "band_invalid")]:
        with pytest.raises(grading.Invalid) as err:
            grading.check_bands(bad)
        assert str(err.value) == code


def test_module_mark_grade_and_average():
    parts = grading.check_assessment([{"name": "Coursework", "weight": 40}, {"name": "Exam", "weight": 60}])
    assert grading.module_mark(parts, {"Coursework": 80}) is None
    mark = grading.module_mark(parts, {"Coursework": 75, "Exam": 66.5})
    assert mark == Decimal("69.9")
    assert grading.grade_of(BANDS, mark)["grade"] == "C"
    assert grading.grade_of(BANDS, 69.96)["grade"] == "A"
    assert grading.grade_of(BANDS, 12)["pass"] is False
    assert grading.average([(4, 15), (2, 10)]) == Decimal("3.20")
    assert grading.average([]) is None
    classes = grading.check_classes([{"min": 2, "name": "Pass"}, {"min": 3.5, "name": "Distinction"}], "gpa")
    assert grading.class_of(classes, Decimal("3.20")) == "Pass"
    assert grading.class_of(classes, 1.9) is None
    with pytest.raises(grading.Invalid):
        grading.check_classes([{"min": 11, "name": "Too high"}], "gpa")
    with pytest.raises(grading.Invalid):
        grading.check_assessment([{"name": "Exam", "weight": 50}, {"name": "exam", "weight": 50}])
