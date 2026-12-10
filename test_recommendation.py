"""
test_recommendation.py - tests for recommendation.py

Run all tests:        python -m unittest test_recommendation -v
Run one test:         python -m unittest test_recommendation.TestWaitEstimate.test_enough_observations -v

Two kinds of tests
------------------
1. UNIT TESTS use tiny tables built in memory (names start with "TEST_").
   They exist ONLY to check the logic. They are never saved as CSV files and
   are never shown in the app.
2. REAL-DATA TESTS (class TestWithUploadedCsv) read your actual files in the
   data/ folder. They are skipped automatically if the files are missing.
"""

import os
import unittest

import pandas as pd

import recommendation as qw

# ----------------------------------------------------------------------
# Test fixture: a tiny, clearly fake world used only by the unit tests
# ----------------------------------------------------------------------
# Campus TEST_A: classroom CLASS_A and outlets F1..F5
# Campus TEST_B: classroom CLASS_B and outlet FB1
#
#   Outlet  walk there  walk back  purchase  queue obs (Mon 12:00)   Expected
#   F1          3           4         10      4, 6, 8   (mean 6)     total 23
#   F2          5           5          8      1, 1, 1   (mean 1)     total 19
#   F3          2           2          5      only 2 observations     excluded
#   F4          2        (no route)    5      3, 3, 3                 excluded
#   F5          2           2          5      no observations at all  excluded
#
# Note the route F2: 5 minutes there, 5 back. F1 is directional: 3 there, 4 back.

DAY_OF_WEEK = "Monday"
TIME = "12:10"          # falls in the 12:00 band


def make_observations(rows):
    """rows = list of (location_id, campus_id, weekday, time, wait, simulated)."""
    return pd.DataFrame(rows, columns=["location_id", "campus_id", "day_of_week",
                                       "observation_time", "wait_time_min",
                                       "is_simulated"])


def build_test_data(extra_obs=None):
    """Create the in-memory tables and run them through preprocess_data()."""
    locations = pd.DataFrame([
        # location_id, campus_id, name, type, category, purchase, active
        ["CLASS_A", "TEST_A", "Class A", "classroom", None, None, True],
        ["F1", "TEST_A", "Outlet 1", "food", "Rice meals", 10, True],
        ["F2", "TEST_A", "Outlet 2", "food", "Fast food", 8, True],
        ["F3", "TEST_A", "Outlet 3", "food", "Rice meals", 5, True],
        ["F4", "TEST_A", "Outlet 4", "food", "Rice meals", 5, True],
        ["F5", "TEST_A", "Outlet 5", "food", "Rice meals", 5, True],
        ["CLASS_B", "TEST_B", "Class B", "classroom", None, None, True],
        ["FB1", "TEST_B", "Outlet B1", "food", "Rice meals", 6, True],
    ], columns=["location_id", "campus_id", "location_name", "location_type",
                "category", "purchase_eating_time_min", "is_active"])

    travel = pd.DataFrame([
        # campus, from, to, minutes
        ["TEST_A", "CLASS_A", "F1", 3], ["TEST_A", "F1", "CLASS_A", 4],
        ["TEST_A", "CLASS_A", "F2", 5], ["TEST_A", "F2", "CLASS_A", 5],
        ["TEST_A", "CLASS_A", "F3", 2], ["TEST_A", "F3", "CLASS_A", 2],
        ["TEST_A", "CLASS_A", "F4", 2],            # F4 -> CLASS_A is MISSING
        ["TEST_A", "CLASS_A", "F5", 2], ["TEST_A", "F5", "CLASS_A", 2],
        ["TEST_B", "CLASS_B", "FB1", 1], ["TEST_B", "FB1", "CLASS_B", 1],
    ], columns=["campus_id", "origin_id", "destination_id", "travel_time_min"])

    rows = []
    for wait in (4, 6, 8):                                   # F1: enough
        rows.append(("F1", "TEST_A", DAY_OF_WEEK, "12:05", wait, True))
    for minute in (1, 2, 3):                                 # F2: enough
        rows.append(("F2", "TEST_A", DAY_OF_WEEK, f"12:0{minute}", 1, True))
    for wait in (2, 4):                                      # F3: only 2
        rows.append(("F3", "TEST_A", DAY_OF_WEEK, "12:07", wait, True))
    for wait in (3, 3, 3):                                   # F4: has obs
        rows.append(("F4", "TEST_A", DAY_OF_WEEK, "12:08", wait, True))
    # F5: intentionally NO observations
    for wait in (2, 2, 2):                                   # campus B outlet
        rows.append(("FB1", "TEST_B", DAY_OF_WEEK, "12:09", wait, True))

    if extra_obs:
        rows.extend(extra_obs)

    return qw.preprocess_data(locations, make_observations(rows), travel)


# ----------------------------------------------------------------------
# Time bands
# ----------------------------------------------------------------------
class TestTimeBands(unittest.TestCase):

    def test_band_boundaries(self):
        # 11:00-11:29 -> 11:00 ; 11:30-11:59 -> 11:30 ; 12:00 -> 12:00
        self.assertEqual(qw.get_time_band("11:00"), "11:00")
        self.assertEqual(qw.get_time_band("11:29"), "11:00")
        self.assertEqual(qw.get_time_band("11:30"), "11:30")
        self.assertEqual(qw.get_time_band("11:59"), "11:30")
        self.assertEqual(qw.get_time_band("12:00"), "12:00")

    def test_single_digit_hour_and_label(self):
        self.assertEqual(qw.get_time_band("9:05"), "09:00")
        self.assertEqual(qw.band_label("11:30"), "11:30–11:59")

    def test_invalid_time_raises_error(self):
        for bad in ("25:00", "abc", "12:75", ""):
            with self.assertRaises(ValueError):
                qw.get_time_band(bad)


# ----------------------------------------------------------------------
# Queue estimation
# ----------------------------------------------------------------------
class TestWaitEstimate(unittest.TestCase):

    def setUp(self):
        self.obs = build_test_data()["observations"]

    def test_enough_observations(self):
        """F1 has 3 matching observations (4, 6, 8) -> reliable, mean 6."""
        result = qw.estimate_wait(self.obs, "F1", "Monday", "12:00")
        self.assertEqual(result["status"], "reliable")
        self.assertEqual(result["mean_wait"], 6.0)
        self.assertEqual(result["n_observations"], 3)
        self.assertEqual(result["wait_min"], 4.0)
        self.assertEqual(result["wait_max"], 8.0)

    def test_fewer_than_three_observations_no_fallback(self):
        """F3 has only 2 -> NO mean is given (never a fake number or 0)."""
        result = qw.estimate_wait(self.obs, "F3", "Monday", "12:00",
                                  allow_fallback=False)
        self.assertEqual(result["status"], "insufficient")
        self.assertIsNone(result["mean_wait"])
        self.assertEqual(result["n_observations"], 2)

    def test_fallback_is_used_and_disclosed(self):
        """2 Monday obs + 2 Tuesday obs in the same band: fallback uses all 4."""
        extra = [("F3", "TEST_A", "Tuesday", "12:10", 6, True),
                 ("F3", "TEST_A", "Tuesday", "12:11", 8, True)]
        obs = build_test_data(extra)["observations"]
        result = qw.estimate_wait(obs, "F3", "Monday", "12:00")
        self.assertEqual(result["status"], "fallback")
        self.assertTrue(result["used_fallback"])
        self.assertEqual(result["mean_wait"], 5.0)        # (2+4+6+8)/4
        self.assertEqual(result["n_observations"], 4)

    def test_no_matching_observations_at_all(self):
        """F5 has nothing -> 'no_data', never treated as a zero-minute wait."""
        result = qw.estimate_wait(self.obs, "F5", "Monday", "12:00")
        self.assertEqual(result["status"], "no_data")
        self.assertIsNone(result["mean_wait"])

    def test_other_weekday_only_is_not_exact_match(self):
        """F1 has Monday data only. Asking for Tuesday must not return the
        Monday mean as if it were exact; with fallback it is flagged."""
        exact_only = qw.estimate_wait(self.obs, "F1", "Tuesday", "12:00",
                                      allow_fallback=False)
        self.assertEqual(exact_only["status"], "no_data")
        flagged = qw.estimate_wait(self.obs, "F1", "Tuesday", "12:00")
        self.assertEqual(flagged["status"], "fallback")

    def test_simulated_real_and_mixed_sources(self):
        """Source labelling: all simulated, all real, and a mix."""
        def source_for(flags):
            rows = [("X", "TEST_A", "Monday", "12:00", 5, f) for f in flags]
            frame = make_observations(rows)
            frame["time_band"] = "12:00"
            return qw.estimate_wait(frame, "X", "Monday", "12:00")["source_type"]

        self.assertEqual(source_for([True, True, True]), "SIMULATED")
        self.assertEqual(source_for([False, False, False]), "REAL")
        self.assertEqual(source_for([True, False, True]), "MIXED")


# ----------------------------------------------------------------------
# Travel times
# ----------------------------------------------------------------------
class TestTravelTimes(unittest.TestCase):

    def setUp(self):
        self.travel = build_test_data()["travel_times"]

    def test_routes_are_directional(self):
        """CLASS_A -> F1 is 3 minutes, but F1 -> CLASS_A is 4."""
        self.assertEqual(qw.get_travel_time(self.travel, "TEST_A", "CLASS_A", "F1"), 3)
        self.assertEqual(qw.get_travel_time(self.travel, "TEST_A", "F1", "CLASS_A"), 4)

    def test_missing_route_returns_none_not_zero(self):
        self.assertIsNone(qw.get_travel_time(self.travel, "TEST_A", "F4", "CLASS_A"))

    def test_route_is_not_found_under_wrong_campus(self):
        self.assertIsNone(qw.get_travel_time(self.travel, "TEST_B", "CLASS_A", "F1"))


# ----------------------------------------------------------------------
# Full recommendation
# ----------------------------------------------------------------------
class TestRecommend(unittest.TestCase):

    def setUp(self):
        self.data = build_test_data()

    def run_search(self, break_minutes, **overrides):
        args = dict(campus_id="TEST_A", current_location_id="CLASS_A",
                    next_location_id="CLASS_A", break_minutes=break_minutes,
                    weekday=DAY_OF_WEEK, current_time=TIME)
        args.update(overrides)
        return qw.recommend(self.data, **args)

    def test_total_time_and_ranking(self):
        """Break 30: F1 total = 3+6+10+4 = 23, F2 total = 5+1+8+5 = 19."""
        result = self.run_search(30)
        self.assertEqual(result["status"], "ok")
        ids = [o["location_id"] for o in result["recommendations"]]
        self.assertEqual(ids, ["F2", "F1"])               # lowest total first
        best, second = result["recommendations"]
        self.assertEqual(best["total_time"], 19)
        self.assertEqual(best["remaining_buffer"], 11)
        self.assertEqual(second["total_time"], 23)
        self.assertEqual(second["remaining_buffer"], 7)
        self.assertEqual(best["rank"], 1)
        self.assertTrue(best["explanation"])

    def test_infeasible_outlet_is_filtered_out(self):
        """Break 20: F1 needs 23 min -> not recommended, listed as infeasible."""
        result = self.run_search(20)
        self.assertEqual([o["location_id"] for o in result["recommendations"]], ["F2"])
        self.assertEqual([o["location_id"] for o in result["infeasible"]], ["F1"])
        self.assertEqual(result["infeasible"][0]["shortfall"], 3)

    def test_exact_fit_is_feasible(self):
        """total_time <= break time: 19 minutes of break fits F2 exactly."""
        result = self.run_search(19)
        self.assertEqual([o["location_id"] for o in result["recommendations"]], ["F2"])
        self.assertEqual(result["recommendations"][0]["remaining_buffer"], 0)

    def test_no_outlet_is_feasible(self):
        """Break 10: nothing fits -> exact required sentence, no recommendations."""
        result = self.run_search(10)
        self.assertEqual(result["status"], "no_feasible")
        self.assertEqual(result["recommendations"], [])
        self.assertTrue(result["message"].startswith(qw.NO_FEASIBLE_MESSAGE))
        self.assertGreater(len(result["infeasible"]), 0)

    def test_missing_route_excludes_only_that_outlet(self):
        """F4 has no walk-back route: excluded with a reason, others still work."""
        result = self.run_search(30)
        excluded = {e["location_id"]: e["reason_code"] for e in result["excluded"]}
        self.assertEqual(excluded["F4"], "missing_route_to_class")
        self.assertNotIn("F4", [o["location_id"] for o in result["recommendations"]])

    def test_insufficient_and_missing_data_are_excluded_not_zeroed(self):
        """F3 (2 obs) and F5 (0 obs) must be excluded, never ranked with wait=0."""
        result = self.run_search(60)                      # huge break: all would fit
        excluded = {e["location_id"]: e["reason_code"] for e in result["excluded"]}
        self.assertEqual(excluded["F3"], "insufficient_queue_data")
        self.assertEqual(excluded["F5"], "no_queue_data")
        ranked_ids = [o["location_id"] for o in result["recommendations"]]
        self.assertNotIn("F3", ranked_ids)
        self.assertNotIn("F5", ranked_ids)

    def test_different_campuses_are_not_mixed(self):
        # a) Campus A search returns only campus A outlets
        result = self.run_search(60)
        for outlet in result["recommendations"] + result["excluded"]:
            self.assertNotEqual(outlet["location_id"], "FB1")
        # b) a classroom from campus B is rejected for campus A
        wrong = self.run_search(60, next_location_id="CLASS_B")
        self.assertEqual(wrong["status"], "invalid_input")
        # c) campus B works on its own and only shows its own outlet
        campus_b = self.run_search(60, campus_id="TEST_B",
                                   current_location_id="CLASS_B",
                                   next_location_id="CLASS_B")
        self.assertEqual([o["location_id"] for o in campus_b["recommendations"]], ["FB1"])

    def test_mixed_real_and_simulated_is_reported(self):
        """F2 gets one REAL and two SIMULATED observations -> source is MIXED."""
        data = build_test_data()
        obs = data["observations"]
        f2_rows = obs[(obs["location_id"] == "F2")].index
        obs.loc[f2_rows[0], "is_simulated"] = False       # make one row 'real'
        result = qw.recommend(data, "TEST_A", "CLASS_A", "CLASS_A", 30,
                              DAY_OF_WEEK, TIME)
        f2 = [o for o in result["recommendations"] if o["location_id"] == "F2"][0]
        self.assertEqual(f2["data_source_type"], "MIXED")

    def test_simulated_data_gets_a_warning(self):
        result = self.run_search(30)
        warnings = " ".join(result["recommendations"][0]["warnings"])
        self.assertIn("mô phỏng", warnings)

    def test_no_data_for_weekday_or_time_band(self):
        """Saturday and 09:00 have no observations -> clear 'outside_coverage'."""
        saturday = self.run_search(30, weekday="Saturday")
        self.assertEqual(saturday["status"], "outside_coverage")
        self.assertEqual(saturday["recommendations"], [])

        early = self.run_search(30, current_time="09:00")
        self.assertEqual(early["status"], "outside_coverage")
        self.assertEqual(early["suggested_time_band"], "12:00")   # nearest band

    def test_category_filter(self):
        result = self.run_search(60, category="Fast food")
        self.assertEqual([o["location_id"] for o in result["recommendations"]], ["F2"])

    def test_invalid_inputs(self):
        self.assertEqual(self.run_search(0)["status"], "invalid_input")
        self.assertEqual(self.run_search(-5)["status"], "invalid_input")
        self.assertEqual(self.run_search(30, weekday="Funday")["status"], "invalid_input")
        self.assertEqual(self.run_search(30, current_time="99:99")["status"], "invalid_input")
        self.assertEqual(self.run_search(30, campus_id="NOPE")["status"], "invalid_input")

    def test_worst_case_warning(self):
        """Break 24: F1 total is 23 (fits), but if its queue were as long as the
        longest observed (8 instead of 6) the total would be 25 -> warn."""
        result = self.run_search(24)
        f1 = [o for o in result["recommendations"] if o["location_id"] == "F1"][0]
        self.assertTrue(any("muộn" in w for w in f1["warnings"]))


# ----------------------------------------------------------------------
# Preprocessing errors
# ----------------------------------------------------------------------
class TestPreprocessing(unittest.TestCase):

    def test_missing_column_gives_clear_error(self):
        data = build_test_data()
        broken = data["observations"].drop(columns=["wait_time_min", "time_band"])
        with self.assertRaises(qw.DataError):
            qw.preprocess_data(data["locations"], broken, data["travel_times"])

    def test_missing_wait_is_an_error_not_zero(self):
        data = build_test_data()
        broken = data["observations"].drop(columns=["time_band"]).copy()
        broken.loc[broken.index[0], "wait_time_min"] = None
        with self.assertRaises(qw.DataError):
            qw.preprocess_data(data["locations"], broken, data["travel_times"])


# ----------------------------------------------------------------------
# Tests that use YOUR uploaded CSV files (data/ folder)
# ----------------------------------------------------------------------
DATA_FOLDER = os.environ.get("QUEUEWISE_DATA", "data")
CSV_PRESENT = all(os.path.exists(os.path.join(DATA_FOLDER, f)) for f in
                  ("locations.csv", "queue_observations.csv", "travel_times.csv"))


@unittest.skipUnless(CSV_PRESENT, "CSV files not found in the data/ folder")
class TestWithUploadedCsv(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.data = qw.load_data(DATA_FOLDER)

    def test_files_load_and_all_data_is_simulated(self):
        obs = self.data["observations"]
        self.assertEqual(len(obs), 2400)
        self.assertTrue(obs["is_simulated"].all())

    def test_every_outlet_weekday_band_cell_has_enough_data(self):
        counts = self.data["observations"].groupby(
            ["location_id", "day_of_week", "time_band"]).size()
        self.assertEqual(len(counts), 800)
        self.assertGreaterEqual(counts.min(), qw.MIN_OBSERVATIONS)

    def test_wait_estimate_matches_independent_calculation(self):
        """LOC005, Monday, 12:00 band: compare with a plain pandas calculation."""
        obs = self.data["observations"]
        rows = obs[(obs["location_id"] == "LOC005") & (obs["day_of_week"] == "Monday")
                   & (obs["observation_time"] >= "12:00")
                   & (obs["observation_time"] <= "12:29")]
        expected = round(float(rows["wait_time_min"].mean()), 2)
        result = qw.estimate_wait(obs, "LOC005", "Monday", "12:00")
        self.assertEqual(result["mean_wait"], expected)
        self.assertEqual(result["source_type"], "SIMULATED")

    def test_campus_a_recommendation_uses_correct_routes(self):
        """LOC005: 3 min there, 3 min back, 5 min purchase (from the CSV files)."""
        result = qw.recommend(self.data, "CAMPUS_A", "LOC021", "LOC021", 40,
                              "Monday", "12:00")
        self.assertEqual(result["status"], "ok")
        loc5 = [o for o in result["recommendations"] if o["location_id"] == "LOC005"][0]
        self.assertEqual(loc5["travel_to_food"], 3)
        self.assertEqual(loc5["travel_to_next_class"], 3)
        self.assertEqual(loc5["purchase_eating_time"], 5)
        self.assertAlmostEqual(
            loc5["total_time"], 3 + loc5["estimated_wait"] + 5 + 3, places=2)
        # every recommendation must belong to campus A (LOC001-LOC010)
        for outlet in result["recommendations"]:
            self.assertLessEqual(outlet["location_id"], "LOC010")

    def test_asymmetric_route_is_respected(self):
        """The CSV has LOC021->LOC002 = 7 min and LOC002->LOC021 = 8 min."""
        result = qw.recommend(self.data, "CAMPUS_A", "LOC021", "LOC021", 60,
                              "Monday", "12:00")
        loc2 = [o for o in result["recommendations"] if o["location_id"] == "LOC002"][0]
        self.assertEqual(loc2["travel_to_food"], 7)
        self.assertEqual(loc2["travel_to_next_class"], 8)

    def test_campus_b_only_returns_campus_b_outlets(self):
        result = qw.recommend(self.data, "CAMPUS_B", "LOC022", "LOC022", 60,
                              "Wednesday", "12:00")
        self.assertEqual(result["status"], "ok")
        for outlet in result["recommendations"]:
            self.assertGreaterEqual(outlet["location_id"], "LOC011")

    def test_cross_campus_classroom_is_rejected(self):
        result = qw.recommend(self.data, "CAMPUS_A", "LOC021", "LOC022", 30,
                              "Monday", "12:00")
        self.assertEqual(result["status"], "invalid_input")

    def test_short_break_has_no_feasible_outlet(self):
        result = qw.recommend(self.data, "CAMPUS_A", "LOC021", "LOC021", 5,
                              "Monday", "12:00")
        self.assertEqual(result["status"], "no_feasible")
        self.assertTrue(result["message"].startswith(qw.NO_FEASIBLE_MESSAGE))

    def test_weekend_and_early_morning_are_outside_coverage(self):
        weekend = qw.recommend(self.data, "CAMPUS_A", "LOC021", "LOC021", 30,
                               "Saturday", "12:00")
        self.assertEqual(weekend["status"], "outside_coverage")
        early = qw.recommend(self.data, "CAMPUS_A", "LOC021", "LOC021", 30,
                             "Monday", "08:00")
        self.assertEqual(early["status"], "outside_coverage")
        self.assertEqual(early["suggested_time_band"], "10:30")


if __name__ == "__main__":
    unittest.main(verbosity=2)
