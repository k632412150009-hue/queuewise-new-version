"""
test_data_loader.py - tests for data validation (data_loader.py)

Run:  python -m unittest test_data_loader -v

Each test starts from a COPY of your real CSV data, breaks exactly one thing
in memory, and checks that validation notices it. Nothing is written to disk.
"""

import unittest

import pandas as pd

import data_loader as dl

DATA_FOLDER = "data"


def fresh_raw():
    return dl.read_raw_files(DATA_FOLDER)


class TestValidation(unittest.TestCase):

    def test_uploaded_files_are_valid(self):
        data, errors, warnings = dl.load_and_validate(DATA_FOLDER)
        self.assertEqual(errors, [])
        self.assertIsNotNone(data)
        self.assertIn("time_band", data["observations"].columns)

    def test_missing_folder_gives_clear_error(self):
        data, errors, _ = dl.load_and_validate("no_such_folder")
        self.assertIsNone(data)
        self.assertTrue(errors)

    def test_missing_column(self):
        raw = fresh_raw()
        raw["observations"] = raw["observations"].drop(columns=["wait_time_min"])
        errors, _ = dl.validate_raw(raw)
        self.assertTrue(any("wait_time_min" in e for e in errors))

    def test_duplicate_location_id(self):
        raw = fresh_raw()
        raw["locations"].loc[1, "location_id"] = raw["locations"].loc[0, "location_id"]
        errors, _ = dl.validate_raw(raw)
        self.assertTrue(any("location_id" in e and "trùng" in e for e in errors))

    def test_unknown_location_in_observations(self):
        raw = fresh_raw()
        raw["observations"].loc[0, "location_id"] = "LOC999"
        errors, _ = dl.validate_raw(raw)
        self.assertTrue(any("không tồn tại" in e for e in errors))

    def test_unknown_location_in_routes(self):
        raw = fresh_raw()
        raw["travel_times"].loc[0, "destination_id"] = "LOC999"
        errors, _ = dl.validate_raw(raw)
        self.assertTrue(any("destination_id" in e for e in errors))

    def test_negative_wait_time(self):
        raw = fresh_raw()
        raw["observations"].loc[0, "wait_time_min"] = -3
        errors, _ = dl.validate_raw(raw)
        self.assertTrue(any("âm" in e for e in errors))

    def test_non_numeric_travel_time(self):
        raw = fresh_raw()
        raw["travel_times"]["travel_time_min"] = raw["travel_times"]["travel_time_min"].astype(object)
        raw["travel_times"].loc[0, "travel_time_min"] = "abc"
        errors, _ = dl.validate_raw(raw)
        self.assertTrue(any("không phải số" in e for e in errors))

    def test_empty_wait_time_is_error_not_zero(self):
        raw = fresh_raw()
        raw["observations"].loc[0, "wait_time_min"] = None
        errors, _ = dl.validate_raw(raw)
        self.assertTrue(any("ô trống" in e for e in errors))

    def test_empty_travel_time_is_only_a_warning(self):
        raw = fresh_raw()
        raw["travel_times"].loc[0, "travel_time_min"] = None
        errors, warnings = dl.validate_raw(raw)
        self.assertEqual(errors, [])
        self.assertTrue(any("không tự thay bằng 0" in w for w in warnings))

    def test_campus_mismatch_in_observations(self):
        raw = fresh_raw()
        raw["observations"].loc[0, "campus_id"] = "CAMPUS_A"   # row 0 is an outlet of campus B
        errors, _ = dl.validate_raw(raw)
        self.assertTrue(any("campus_id không khớp" in e for e in errors))

    def test_route_between_two_campuses(self):
        raw = fresh_raw()
        raw["travel_times"].loc[0, "destination_id"] = "LOC022"   # other campus
        errors, _ = dl.validate_raw(raw)
        self.assertTrue(any("hai campus" in e for e in errors))

    def test_weekday_does_not_match_date(self):
        raw = fresh_raw()
        raw["observations"].loc[0, "day_of_week"] = "Sunday"
        errors, _ = dl.validate_raw(raw)
        self.assertTrue(any("day_of_week" in e for e in errors))

    def test_simulated_flag_does_not_match_source(self):
        raw = fresh_raw()
        raw["observations"].loc[0, "is_simulated"] = False       # source says SIMULATED
        errors, _ = dl.validate_raw(raw)
        self.assertTrue(any("is_simulated" in e for e in errors))

    def test_single_classroom_gives_warning(self):
        _, warnings = dl.validate_raw(fresh_raw())
        self.assertTrue(any("chỉ có 1 lớp học" in w for w in warnings))


if __name__ == "__main__":
    unittest.main(verbosity=2)
