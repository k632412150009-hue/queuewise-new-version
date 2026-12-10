"""
recommendation.py - QueueWise recommendation engine (Stage 2)
=============================================================

What this file does
-------------------
Given a campus, a classroom, a break length, a weekday and a time of day,
it decides which food outlets the student can reach, buy food at, and still
get back to class on time.

    total_time = walk_to_food + queue_wait + purchase_eating_time + walk_to_next_class

The file has NO Streamlit code. It only uses pandas, so it can be tested on
its own (see test_recommendation.py) before we build the web page.

Column names used (taken from the uploaded CSV files)
-----------------------------------------------------
locations.csv:          location_id, campus_id, campus_name, location_name,
                        location_type, category, purchase_eating_time_min,
                        is_active, data_source
queue_observations.csv: location_id, campus_id, day_of_week, observation_time,
                        wait_time_min, is_simulated   (+ other columns we keep)
travel_times.csv:       campus_id, origin_id, destination_id, travel_time_min

Golden rules (from the project brief)
-------------------------------------
* Missing data is NEVER silently turned into zero.
* Routes are directional: A -> B is looked up separately from B -> A.
* Campuses are never mixed.
* Simulated vs real observations are always reported.
"""

import os
from datetime import datetime

import pandas as pd

# ----------------------------------------------------------------------
# 1. Constants (change them here, not scattered through the code)
# ----------------------------------------------------------------------

# Minimum number of observations before a mean is considered reliable.
MIN_OBSERVATIONS = 3

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
            "Saturday", "Sunday"]

# Columns the engine needs. If one is missing we stop with a clear error.
REQUIRED_COLUMNS = {
    "locations": ["location_id", "campus_id", "location_name", "location_type",
                  "category", "purchase_eating_time_min", "is_active"],
    "observations": ["location_id", "campus_id", "day_of_week",
                     "observation_time", "wait_time_min", "is_simulated"],
    "travel_times": ["campus_id", "origin_id", "destination_id",
                     "travel_time_min"],
}

# The exact sentence required by the project brief when nothing fits.
NO_FEASIBLE_MESSAGE = "Không có địa điểm nào đáp ứng đủ thời gian nghỉ hiện tại."


class DataError(Exception):
    """Raised when the CSV data is unusable. The message explains why."""


# ----------------------------------------------------------------------
# 2. Loading and preprocessing the three datasets
# ----------------------------------------------------------------------

def load_data(data_folder="data"):
    """Read the three CSV files and return them as a dictionary of DataFrames.

    Returns: {"locations": df, "observations": df, "travel_times": df}
    """
    try:
        # utf-8-sig removes the invisible BOM that locations.csv starts with.
        locations = pd.read_csv(os.path.join(data_folder, "locations.csv"),
                                encoding="utf-8-sig")
        observations = pd.read_csv(
            os.path.join(data_folder, "queue_observations.csv"),
            encoding="utf-8-sig")
        travel_times = pd.read_csv(os.path.join(data_folder, "travel_times.csv"),
                                   encoding="utf-8-sig")
    except FileNotFoundError as error:
        raise DataError(f"Không tìm thấy file dữ liệu: {error.filename}") from error

    return preprocess_data(locations, observations, travel_times)


def preprocess_data(locations, observations, travel_times):
    """Check required columns, clean the text and add the 'time_band' column.

    This accepts DataFrames (not file paths) so tests can pass in small
    in-memory tables.
    """
    frames = {"locations": locations.copy(),
              "observations": observations.copy(),
              "travel_times": travel_times.copy()}

    # --- a) all required columns must exist -------------------------------
    for name, df in frames.items():
        missing = [c for c in REQUIRED_COLUMNS[name] if c not in df.columns]
        if missing:
            raise DataError(f"File '{name}' thiếu các cột bắt buộc: {missing}")

    # --- b) remove accidental spaces around text values --------------------
    for df in frames.values():
        for col in df.columns:
            if df[col].dtype == object or pd.api.types.is_string_dtype(df[col]):
                df[col] = df[col].astype("string").str.strip()

    # --- c) convert TRUE/FALSE-style columns to real booleans --------------
    frames["locations"]["is_active"] = _to_bool(
        frames["locations"]["is_active"], "locations.is_active")
    frames["observations"]["is_simulated"] = _to_bool(
        frames["observations"]["is_simulated"], "observations.is_simulated")

    # --- d) the wait time must be a real number (never filled with 0) ------
    obs = frames["observations"]
    wait = pd.to_numeric(obs["wait_time_min"], errors="coerce")
    if wait.isna().any():
        raise DataError(
            "Cột wait_time_min có giá trị trống hoặc không phải số. "
            "QueueWise không tự thay bằng 0 để tránh gợi ý sai.")
    if (wait < 0).any():
        raise DataError("Cột wait_time_min có giá trị âm.")
    obs["wait_time_min"] = wait

    # --- e) travel and purchase times: invalid values become NaN -----------
    # NaN means "unknown". Later code treats unknown as MISSING, not as 0.
    frames["travel_times"]["travel_time_min"] = pd.to_numeric(
        frames["travel_times"]["travel_time_min"], errors="coerce")
    frames["locations"]["purchase_eating_time_min"] = pd.to_numeric(
        frames["locations"]["purchase_eating_time_min"], errors="coerce")

    # --- f) add the 30-minute time band to every observation ---------------
    try:
        obs["time_band"] = obs["observation_time"].apply(get_time_band)
    except ValueError as error:
        raise DataError(f"observation_time không hợp lệ: {error}") from error

    return frames


def _to_bool(series, column_name):
    """Turn 'TRUE'/'FALSE' (any capitalisation) into True/False."""
    text = series.astype(str).str.strip().str.upper()
    allowed = {"TRUE", "FALSE", "1", "0"}
    if not text.isin(allowed).all():
        raise DataError(f"Cột {column_name} chỉ được chứa TRUE hoặc FALSE.")
    return text.isin({"TRUE", "1"})


# ----------------------------------------------------------------------
# 3. Time bands (30-minute slots)
# ----------------------------------------------------------------------

def _minutes_of_day(value):
    """Convert '11:45', '11:45:30' or a time/datetime object to minutes
    since midnight (11:45 -> 705). Raises ValueError for bad input."""
    if hasattr(value, "hour") and hasattr(value, "minute"):
        return value.hour * 60 + value.minute

    if isinstance(value, str):
        parts = value.strip().split(":")
        if len(parts) in (2, 3) and all(p.isdigit() for p in parts):
            hour, minute = int(parts[0]), int(parts[1])
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                return hour * 60 + minute

    raise ValueError(f"Giờ không hợp lệ: {value!r} (cần dạng HH:MM)")


def get_time_band(time_value):
    """Return the START of the 30-minute band as 'HH:MM'.

    11:00-11:29 -> '11:00'      11:30-11:59 -> '11:30'      12:00 -> '12:00'
    """
    minutes = _minutes_of_day(time_value)
    start = (minutes // 30) * 30          # round DOWN to 00 or 30
    return f"{start // 60:02d}:{start % 60:02d}"


def band_label(band_start):
    """'11:30' -> '11:30–11:59' (text shown to the user)."""
    start = _minutes_of_day(band_start)
    end = start + 29
    return f"{band_start}–{end // 60:02d}:{end % 60:02d}"


def nearest_band(target_band, available_bands):
    """Find the observed band closest to target_band (used for suggestions)."""
    target = _minutes_of_day(target_band)
    return min(available_bands, key=lambda b: abs(_minutes_of_day(b) - target))


# ----------------------------------------------------------------------
# 4 + 5. Estimating queue waiting time and checking data sufficiency
# ----------------------------------------------------------------------

def classify_source(is_simulated_series):
    """Say whether the rows used are SIMULATED, REAL or MIXED."""
    if is_simulated_series.all():
        return "SIMULATED"
    if not is_simulated_series.any():
        return "REAL"
    return "MIXED"


SOURCE_TEXT_VI = {
    "SIMULATED": "dữ liệu mô phỏng, không phải thực tế",
    "REAL": "dữ liệu thực tế",
    "MIXED": "dữ liệu hỗn hợp thực tế và mô phỏng",
    None: "không có dữ liệu",
}


def estimate_wait(observations, location_id, weekday, time_band,
                  min_observations=MIN_OBSERVATIONS, allow_fallback=True):
    """Estimate the queue wait (minutes) for one outlet.

    Steps
    -----
    1. Use observations with the same location + weekday + time band.
       If there are at least `min_observations` -> status 'reliable'.
    2. Otherwise (if allowed) use the SAME outlet and SAME time band across
       all weekdays -> status 'fallback' (clearly disclosed to the user).
    3. Otherwise the mean is NOT given:
         'insufficient' = some data exists but too little
         'no_data'      = no data at all

    Returns a dictionary:
        status, mean_wait (None if not usable), n_observations, wait_min,
        wait_max, source_type, used_fallback, message
    """
    own = observations[observations["location_id"] == location_id]
    exact = own[(own["day_of_week"] == weekday) & (own["time_band"] == time_band)]
    same_band_any_day = own[own["time_band"] == time_band]

    # Case 1: enough exact observations
    if len(exact) >= min_observations:
        return _summarise(exact, "reliable", used_fallback=False)

    # Case 2: fallback to the same time band on other weekdays
    if allow_fallback and len(same_band_any_day) >= min_observations:
        return _summarise(same_band_any_day, "fallback", used_fallback=True,
                          n_exact=len(exact))

    # Case 3: no usable estimate. Never return 0 here.
    n_available = max(len(exact), len(same_band_any_day) if allow_fallback else 0)
    if n_available > 0:
        status = "insufficient"
        message = (f"Chỉ có {n_available} lượt quan sát (cần ít nhất "
                   f"{min_observations}) nên không đưa ra thời gian chờ.")
    else:
        status = "no_data"
        message = "Chưa có lượt quan sát nào cho khung giờ này."

    return {"status": status, "mean_wait": None, "n_observations": n_available,
            "wait_min": None, "wait_max": None, "source_type": None,
            "used_fallback": False, "message": message}


def _summarise(rows, status, used_fallback, n_exact=None):
    """Build the result dictionary for a usable estimate."""
    source = classify_source(rows["is_simulated"])
    mean_wait = round(float(rows["wait_time_min"].mean()), 2)

    if used_fallback:
        message = (f"Chỉ có {n_exact} lượt quan sát đúng thứ này (cần ít nhất "
                   f"{MIN_OBSERVATIONS}). Đang dùng trung bình của {len(rows)} lượt "
                   f"cùng khung giờ ở các ngày khác — ước tính dự phòng.")
    else:
        message = f"Dựa trên {len(rows)} lượt quan sát ({SOURCE_TEXT_VI[source]})."

    return {"status": status, "mean_wait": mean_wait, "n_observations": len(rows),
            "wait_min": float(rows["wait_time_min"].min()),
            "wait_max": float(rows["wait_time_min"].max()),
            "source_type": source, "used_fallback": used_fallback,
            "message": message}


# ----------------------------------------------------------------------
# 6. Directed walking time
# ----------------------------------------------------------------------

def get_travel_time(travel_times, campus_id, origin_id, destination_id):
    """Walking minutes from origin to destination in ONE campus.

    Directional: (A, B) and (B, A) are different rows.
    Returns None if the route is missing (never 0).
    """
    rows = travel_times[(travel_times["campus_id"] == campus_id)
                        & (travel_times["origin_id"] == origin_id)
                        & (travel_times["destination_id"] == destination_id)]
    if len(rows) == 0:
        return None
    if len(rows) > 1:
        raise DataError(f"Có {len(rows)} dòng trùng cho tuyến "
                        f"{origin_id} → {destination_id}.")
    value = rows.iloc[0]["travel_time_min"]
    return None if pd.isna(value) else float(value)


# ----------------------------------------------------------------------
# 7. Total time, feasibility and ranking helpers
# ----------------------------------------------------------------------

def calculate_total_time(travel_to_food, estimated_wait, purchase_eating_time,
                         travel_to_next_class):
    """total_time = walk there + queue + buying/eating + walk to next class."""
    return round(travel_to_food + estimated_wait + purchase_eating_time
                 + travel_to_next_class, 2)


def is_feasible(total_time, break_minutes):
    """An outlet is feasible only if the whole trip fits in the break."""
    return total_time <= break_minutes


def rank_outlets(feasible_list):
    """Sort feasible outlets and add a 'rank' number (1 = best).

    Order (from the brief): 1) lowest total time, 2) highest remaining buffer,
    3) lowest estimated wait. Note: for one search the buffer is
    (break - total), so rule 2 gives the same order as rule 1; rule 3 is what
    actually breaks ties between outlets with the same total.
    """
    ordered = sorted(feasible_list,
                     key=lambda o: (o["total_time"], -o["remaining_buffer"],
                                    o["estimated_wait"]))
    for position, outlet in enumerate(ordered, start=1):
        outlet["rank"] = position
    return ordered


def _fmt(number):
    """12.0 -> '12', 17.33 -> '17.3' (same rounding as the screen)."""
    return f"{round(float(number), 1):g}"


# ----------------------------------------------------------------------
# 8 + 9. The main function: build structured recommendation results
# ----------------------------------------------------------------------

def recommend(data, campus_id, current_location_id, next_location_id,
              break_minutes, weekday, current_time, category=None,
              min_observations=MIN_OBSERVATIONS, allow_fallback=True):
    """Return recommendations as a dictionary (easy to show in Streamlit).

    Result keys
    -----------
    status          'ok' | 'no_feasible' | 'insufficient_data' |
                    'outside_coverage' | 'invalid_input'
    message         one sentence for the user
    query           the inputs, including the time band that was derived
    recommendations ranked feasible outlets (each with an explanation)
    infeasible      outlets that were calculated but do not fit the break
    excluded        outlets that could NOT be calculated (missing data) + reason
    """
    locations = data["locations"]
    observations = data["observations"]
    travel_times = data["travel_times"]

    # ---- Step 1: validate the user's inputs ------------------------------
    problem = _check_inputs(locations, campus_id, current_location_id,
                            next_location_id, break_minutes, weekday)
    if problem:
        return _empty_result("invalid_input", problem)

    try:
        time_band = get_time_band(current_time)
    except ValueError as error:
        return _empty_result("invalid_input", str(error))

    query = {"campus_id": campus_id, "current_location_id": current_location_id,
             "next_location_id": next_location_id,
             "break_minutes": break_minutes, "weekday": weekday,
             "time_band": time_band, "time_band_label": band_label(time_band),
             "category": category}

    # ---- Step 2: do we have ANY data for this weekday / time band? -------
    campus_obs = observations[observations["campus_id"] == campus_id]
    covered_days = set(campus_obs["day_of_week"])
    covered_bands = sorted(set(campus_obs["time_band"]))

    if weekday not in covered_days:
        result = _empty_result(
            "outside_coverage",
            f"Chưa có dữ liệu hàng chờ cho {weekday}. Dữ liệu hiện có cho: "
            f"{', '.join(d for d in WEEKDAYS if d in covered_days)}.")
        result["query"] = query
        return result

    if time_band not in covered_bands:
        suggestion = nearest_band(time_band, covered_bands)
        result = _empty_result(
            "outside_coverage",
            f"Khung giờ {band_label(time_band)} nằm ngoài dữ liệu hiện có "
            f"({band_label(covered_bands[0])} đến {band_label(covered_bands[-1])}). "
            f"Khung giờ gần nhất có dữ liệu: {band_label(suggestion)}.")
        result["query"] = query
        result["suggested_time_band"] = suggestion
        return result

    # ---- Step 3: pick the food outlets of this campus only ---------------
    outlets = locations[(locations["campus_id"] == campus_id)
                        & (locations["location_type"] == "food")
                        & (locations["is_active"])]
    if category:
        outlets = outlets[outlets["category"] == category]
    if len(outlets) == 0:
        result = _empty_result("invalid_input",
                               "Không có địa điểm ăn uống nào khớp với lựa chọn.")
        result["query"] = query
        return result

    # ---- Step 4: calculate every outlet ----------------------------------
    feasible, infeasible, excluded = [], [], []

    for _, outlet in outlets.iterrows():
        outlet_id = outlet["location_id"]
        name = outlet["location_name"]

        # 4a. directed walking times (class -> outlet, outlet -> next class)
        walk_there = get_travel_time(travel_times, campus_id,
                                     current_location_id, outlet_id)
        walk_back = get_travel_time(travel_times, campus_id,
                                    outlet_id, next_location_id)
        purchase = outlet["purchase_eating_time_min"]

        if walk_there is None:
            excluded.append(_excluded(outlet_id, name, "missing_route_to_food",
                                      "Thiếu dữ liệu đường đi từ lớp học hiện tại đến địa điểm."))
            continue
        if walk_back is None:
            excluded.append(_excluded(outlet_id, name, "missing_route_to_class",
                                      "Thiếu dữ liệu đường đi từ địa điểm đến lớp học tiếp theo."))
            continue
        if pd.isna(purchase):
            excluded.append(_excluded(outlet_id, name, "missing_purchase_time",
                                      "Thiếu thời gian mua/ăn của địa điểm."))
            continue

        # 4b. queue estimate (may be unusable -> exclude, never use 0)
        wait = estimate_wait(observations, outlet_id, weekday, time_band,
                             min_observations, allow_fallback)
        if wait["mean_wait"] is None:
            reason_code = ("insufficient_queue_data" if wait["status"] == "insufficient"
                           else "no_queue_data")
            excluded.append(_excluded(outlet_id, name, reason_code, wait["message"]))
            continue

        # 4c. total time and feasibility
        total = calculate_total_time(walk_there, wait["mean_wait"],
                                     float(purchase), walk_back)
        buffer_left = round(break_minutes - total, 2)

        record = {
            "location_id": outlet_id, "name": name,
            "category": outlet["category"],
            "travel_to_food": walk_there,
            "estimated_wait": wait["mean_wait"],
            "purchase_eating_time": float(purchase),
            "travel_to_next_class": walk_back,
            "total_time": total, "remaining_buffer": buffer_left,
            "wait_status": wait["status"],            # reliable / fallback
            "n_observations": wait["n_observations"],
            "wait_min": wait["wait_min"], "wait_max": wait["wait_max"],
            "data_source_type": wait["source_type"],  # SIMULATED/REAL/MIXED
            "warnings": [],
        }

        if is_feasible(total, break_minutes):
            _add_warnings(record, wait, break_minutes)
            record["explanation"] = _explain(record, wait)
            feasible.append(record)
        else:
            record["shortfall"] = round(total - break_minutes, 2)
            record["reason"] = (f"Cần {_fmt(total)} phút, vượt thời gian nghỉ "
                                f"{_fmt(break_minutes)} phút là {_fmt(record['shortfall'])} phút.")
            infeasible.append(record)

    # ---- Step 5: rank and choose the status message ----------------------
    ranked = rank_outlets(feasible)
    infeasible.sort(key=lambda o: o["total_time"])

    if ranked:
        status = "ok"
        message = f"Tìm thấy {len(ranked)} địa điểm phù hợp với thời gian nghỉ của bạn."
    elif infeasible:
        status = "no_feasible"
        message = NO_FEASIBLE_MESSAGE
    else:
        status = "insufficient_data"
        message = ("Không đủ dữ liệu để tính toán cho bất kỳ địa điểm nào "
                   "trong khung giờ này.")

    # Be open about outlets we could not evaluate.
    if excluded and status in ("ok", "no_feasible"):
        message += (f" ({len(excluded)} địa điểm không được đánh giá "
                    f"do thiếu dữ liệu.)")

    return {"status": status, "message": message, "query": query,
            "recommendations": ranked, "infeasible": infeasible,
            "excluded": excluded}


# ----------------------------------------------------------------------
# Small private helpers used by recommend()
# ----------------------------------------------------------------------

def _empty_result(status, message):
    """A result with no outlets (used for errors and 'no data' cases)."""
    return {"status": status, "message": message, "query": None,
            "recommendations": [], "infeasible": [], "excluded": []}


def _excluded(location_id, name, reason_code, reason):
    return {"location_id": location_id, "name": name,
            "reason_code": reason_code, "reason": reason}


def _check_inputs(locations, campus_id, current_id, next_id, break_minutes,
                  weekday):
    """Return an error message (string) or None if the inputs are fine."""
    if campus_id not in set(locations["campus_id"]):
        return f"Cơ sở '{campus_id}' không tồn tại trong dữ liệu."

    # Each classroom must exist, be a classroom, and belong to the chosen campus.
    for label, loc_id in (("hiện tại", current_id), ("tiếp theo", next_id)):
        match = locations[locations["location_id"] == loc_id]
        if len(match) == 0:
            return f"Lớp học {label} '{loc_id}' không tồn tại."
        row = match.iloc[0]
        if row["location_type"] != "classroom":
            return f"Địa điểm {label} '{loc_id}' không phải là lớp học."
        if row["campus_id"] != campus_id:
            return (f"Lớp học {label} '{loc_id}' không thuộc cơ sở đã chọn. "
                    f"QueueWise không gợi ý giữa các cơ sở khác nhau.")

    if isinstance(break_minutes, bool) or not isinstance(break_minutes, (int, float)) \
            or break_minutes <= 0:
        return "Thời gian nghỉ phải là một số phút lớn hơn 0."

    if weekday not in WEEKDAYS:
        return f"Thứ '{weekday}' không hợp lệ (dùng tên tiếng Anh, ví dụ Monday)."
    return None


def _add_warnings(record, wait, break_minutes):
    """Attach data-quality warnings the UI can display."""
    if wait["used_fallback"]:
        record["warnings"].append(
            "Ước tính dự phòng: dùng dữ liệu cùng khung giờ ở các ngày khác.")
    if wait["n_observations"] == MIN_OBSERVATIONS:
        record["warnings"].append(
            "Mẫu nhỏ: chỉ đúng số lượt quan sát tối thiểu, trung bình có thể dao động.")
    if wait["source_type"] in ("SIMULATED", "MIXED"):
        record["warnings"].append(
            "Có dữ liệu mô phỏng: đây không phải dự đoán thực tế.")

    # Worst case: what if the queue is as long as the longest we ever saw?
    worst_total = record["total_time"] - record["estimated_wait"] + wait["wait_max"]
    if worst_total > break_minutes:
        record["warnings"].append(
            f"Nếu hàng chờ dài như mức cao nhất từng ghi nhận ({_fmt(wait['wait_max'])} phút), "
            f"bạn có thể bị muộn tiết.")


def _explain(record, wait):
    """One readable explanation for a feasible outlet."""
    text = (f"Địa điểm này đủ thời gian trong giờ nghỉ của bạn, "
            f"còn dư {_fmt(record['remaining_buffer'])} phút trước tiết sau. "
            f"{wait['message']}")
    return text
