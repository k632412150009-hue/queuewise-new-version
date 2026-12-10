"""
data_loader.py - read the three CSV files and VALIDATE them
===========================================================

Why this file exists
--------------------
If the data is wrong (duplicate IDs, a queue record pointing to a location that
does not exist, a negative wait time...) the app could show misleading advice.
So we check everything first. If a serious problem is found, the web app shows
a clear error and refuses to give recommendations.

Main function:
    load_and_validate(data_folder) -> (data, errors, warnings)

    data      dictionary of cleaned DataFrames, or None if there are errors
    errors    list of Vietnamese messages (serious problems -> app stops)
    warnings  list of Vietnamese messages (small issues -> app still runs)
"""

import os

import pandas as pd

from recommendation import preprocess_data

# Columns that must exist in each file (names come from the uploaded CSVs).
REQUIRED = {
    "locations": ["location_id", "campus_id", "campus_name", "location_name",
                  "location_type", "category", "purchase_eating_time_min",
                  "is_active", "data_source"],
    "observations": ["observation_id", "location_id", "campus_id",
                     "observation_date", "day_of_week", "observation_time",
                     "wait_time_min", "crowd_level", "data_source",
                     "is_simulated"],
    "travel_times": ["campus_id", "origin_id", "destination_id",
                     "travel_time_min", "distance_m", "data_source"],
}

FILE_NAMES = {"locations": "locations.csv",
              "observations": "queue_observations.csv",
              "travel_times": "travel_times.csv"}


def read_raw_files(data_folder):
    """Read the CSV files exactly as they are (no cleaning yet)."""
    raw = {}
    for key, file_name in FILE_NAMES.items():
        path = os.path.join(data_folder, file_name)
        if not os.path.exists(path):
            raise FileNotFoundError(f"Không tìm thấy file {file_name} trong thư mục '{data_folder}'.")
        # utf-8-sig removes the hidden BOM mark at the start of some files
        raw[key] = pd.read_csv(path, encoding="utf-8-sig")
    return raw


def validate_raw(raw):
    """Run all checks. Returns (errors, warnings)."""
    errors, warnings = [], []

    # ---- 1. Required columns --------------------------------------------
    for key, columns in REQUIRED.items():
        missing = [c for c in columns if c not in raw[key].columns]
        if missing:
            errors.append(f"File {FILE_NAMES[key]} thiếu cột: {', '.join(missing)}.")
    if errors:               # without the columns we cannot check anything else
        return errors, warnings

    loc, obs, trv = raw["locations"], raw["observations"], raw["travel_times"]

    # ---- 2. Unique IDs ----------------------------------------------------
    _check_unique(loc["location_id"], "location_id", "locations.csv", errors)
    _check_unique(obs["observation_id"], "observation_id", "queue_observations.csv", errors)
    dup_routes = trv.duplicated(["campus_id", "origin_id", "destination_id"]).sum()
    if dup_routes:
        errors.append(f"travel_times.csv có {dup_routes} tuyến đường bị trùng "
                      f"(cùng cơ sở, điểm đi, điểm đến).")

    # ---- 3. Foreign keys: every ID must exist in locations.csv -----------
    known_ids = set(loc["location_id"])
    bad = (~obs["location_id"].isin(known_ids)).sum()
    if bad:
        errors.append(f"queue_observations.csv có {bad} dòng có location_id không tồn tại trong locations.csv.")
    for col in ("origin_id", "destination_id"):
        bad = (~trv[col].isin(known_ids)).sum()
        if bad:
            errors.append(f"travel_times.csv có {bad} dòng có {col} không tồn tại trong locations.csv.")

    # ---- 4. Numeric values: valid and non-negative -----------------------
    _check_numeric(obs["wait_time_min"], "wait_time_min", "queue_observations.csv",
                   errors, warnings, allow_missing=False)
    _check_numeric(trv["travel_time_min"], "travel_time_min", "travel_times.csv",
                   errors, warnings, allow_missing=True)
    _check_numeric(trv["distance_m"], "distance_m", "travel_times.csv",
                   errors, warnings, allow_missing=True)
    food = loc[loc["location_type"] == "food"]
    _check_numeric(food["purchase_eating_time_min"], "purchase_eating_time_min",
                   "locations.csv (quán ăn)", errors, warnings, allow_missing=True)

    # ---- 5. Campus consistency -------------------------------------------
    campus_of = loc.drop_duplicates("location_id").set_index("location_id")["campus_id"]
    if (loc.groupby("campus_id")["campus_name"].nunique() > 1).any():
        errors.append("Một campus_id đang có nhiều campus_name khác nhau trong locations.csv.")

    mismatch = (obs["campus_id"] != obs["location_id"].map(campus_of)) & obs["location_id"].isin(known_ids)
    if mismatch.sum():
        errors.append(f"queue_observations.csv có {mismatch.sum()} dòng có campus_id không khớp với địa điểm.")

    known_route = trv["origin_id"].isin(known_ids) & trv["destination_id"].isin(known_ids)
    route_mismatch = known_route & ((trv["campus_id"] != trv["origin_id"].map(campus_of))
                                    | (trv["campus_id"] != trv["destination_id"].map(campus_of)))
    if route_mismatch.sum():
        errors.append(f"travel_times.csv có {route_mismatch.sum()} tuyến đường nối hai campus khác nhau "
                      f"hoặc sai campus_id.")

    # ---- 6. Dates and weekdays match -------------------------------------
    dates = pd.to_datetime(obs["observation_date"], errors="coerce")
    if dates.isna().any():
        errors.append(f"queue_observations.csv có {dates.isna().sum()} ngày không hợp lệ.")
    else:
        real_weekday = dates.dt.day_name()
        wrong = (real_weekday != obs["day_of_week"].astype(str).str.strip()).sum()
        if wrong:
            errors.append(f"queue_observations.csv có {wrong} dòng có day_of_week không khớp với observation_date.")

    # ---- 7. Simulated flags match data sources ---------------------------
    flag = obs["is_simulated"].astype(str).str.strip().str.upper()
    if not flag.isin(["TRUE", "FALSE"]).all():
        errors.append("Cột is_simulated chỉ được chứa TRUE hoặc FALSE.")
    else:
        says_simulated = obs["data_source"].astype(str).str.strip().str.upper() == "SIMULATED"
        wrong = (says_simulated != (flag == "TRUE")).sum()
        if wrong:
            errors.append(f"queue_observations.csv có {wrong} dòng có is_simulated không khớp với data_source.")

    # ---- 8. Warnings (the app still works) -------------------------------
    n_food = len(food[food["is_active"].astype(str).str.upper() == "TRUE"])
    if n_food == 0:
        errors.append("Không có địa điểm ăn uống nào đang hoạt động.")
    n_class = (loc["location_type"] == "classroom").groupby(loc["campus_id"]).sum()
    for campus, count in n_class.items():
        if count == 0:
            errors.append(f"Campus {campus} không có lớp học nào.")
        elif count == 1:
            warnings.append(f"Campus {campus} hiện chỉ có 1 lớp học trong dữ liệu, "
                            f"nên lớp hiện tại và lớp tiếp theo chỉ có một lựa chọn.")

    return errors, warnings


def load_and_validate(data_folder="data"):
    """Read, validate, then clean the data. Returns (data, errors, warnings)."""
    try:
        raw = read_raw_files(data_folder)
    except FileNotFoundError as error:
        return None, [str(error)], []

    errors, warnings = validate_raw(raw)
    if errors:
        return None, errors, warnings

    # preprocess_data (recommendation.py) cleans types and adds 'time_band'
    data = preprocess_data(raw["locations"], raw["observations"], raw["travel_times"])
    return data, [], warnings


# ----------------------------------------------------------------------
# small helpers
# ----------------------------------------------------------------------

def _check_unique(series, column, file_name, errors):
    duplicates = series.duplicated().sum()
    if duplicates:
        errors.append(f"{file_name}: cột {column} có {duplicates} giá trị bị trùng.")


def _check_numeric(series, column, file_name, errors, warnings, allow_missing):
    """Numbers must be valid and >= 0. Empty cells are an error or a warning."""
    numbers = pd.to_numeric(series, errors="coerce")
    not_a_number = numbers.isna() & series.notna()            # text like "abc"
    empty = series.isna()
    if not_a_number.sum():
        errors.append(f"{file_name}: cột {column} có {not_a_number.sum()} giá trị không phải số.")
    if empty.sum():
        message = f"{file_name}: cột {column} có {empty.sum()} ô trống."
        if allow_missing:
            warnings.append(message + " Các địa điểm liên quan sẽ bị loại khỏi gợi ý (không tự thay bằng 0).")
        else:
            errors.append(message)
    if (numbers < 0).sum():
        errors.append(f"{file_name}: cột {column} có {(numbers < 0).sum()} giá trị âm.")
