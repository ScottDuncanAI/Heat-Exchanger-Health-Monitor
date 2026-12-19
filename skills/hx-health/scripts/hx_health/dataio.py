"""Historian import: explicit tag mapping, explicit units, no silent gap filling.

Each skill declares the measurement roles it understands and the unit each role is
stored in. The user's configuration maps site tags to those roles. A tag in another
unit needs an explicit ``scale`` (and ``offset``), so a gpm meter can never be read as
lb/h by accident.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pandas as pd


def parse_time(values: pd.Series, timezone: str | None) -> pd.Series:
    """Convert timestamps to UTC. Offset-free timestamps need an explicit timezone."""
    if isinstance(values.dtype, pd.DatetimeTZDtype):
        return values.dt.tz_convert("UTC")
    if pd.api.types.is_numeric_dtype(values):
        raise ValueError("Numeric timestamps are not supported; export timestamp text.")
    text = values.astype(str)
    has_offset = text.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", case=False, regex=True)
    if has_offset.all():
        return pd.to_datetime(text, utc=True, format="mixed")
    if has_offset.any():
        raise ValueError("Some timestamps carry a UTC offset and some do not. Export one consistent format.")
    if not timezone:
        raise ValueError("Timestamps have no UTC offset. Set input_timezone in the config, for example America/Chicago.")
    naive = pd.to_datetime(text, format="mixed")
    return naive.dt.tz_localize(timezone, ambiguous="raise", nonexistent="raise").dt.tz_convert("UTC")


def tag_spec(entry: Any, role: str, unit: str) -> dict:
    """Normalize a tag map entry. A bare string means the tag is already in the role's unit."""
    if isinstance(entry, str):
        entry = {"source": entry, "source_unit": unit}
    if not isinstance(entry, dict) or not isinstance(entry.get("source"), str) or not entry["source"].strip():
        raise ValueError(f"Tag for {role!r} needs a source tag name.")
    source_unit = entry.get("source_unit", unit)
    if source_unit != unit and not ("scale" in entry or "offset" in entry):
        raise ValueError(f"{role}: {entry['source']} is in {source_unit}, not {unit}. "
                         "Add an explicit scale (and offset) to convert it.")
    scale, offset = float(entry.get("scale", 1)), float(entry.get("offset", 0))
    if not (math.isfinite(scale) and math.isfinite(offset)) or scale == 0:
        raise ValueError(f"Invalid unit conversion for {role}.")
    return {"source": entry["source"].strip(), "source_unit": source_unit, "scale": scale, "offset": offset}


def _numeric(series: pd.Series, spec: dict, column: str) -> pd.Series:
    if spec.get("text"):
        return series
    value = pd.to_numeric(series, errors="coerce")
    if (series.notna() & value.isna()).any():
        bad = series[series.notna() & value.isna()].iloc[0]
        raise ValueError(f"Non-numeric value {bad!r} in {spec['source']} ({column}). "
                         "Export bad values as blank, or map the tag as text.")
    return value * spec["scale"] + spec["offset"]


def read_export(source: Path, config: dict, columns: dict[str, dict]) -> pd.DataFrame:
    """Read a wide or long historian export into one aligned frame.

    ``columns`` maps each output column to its normalized tag spec (see :func:`tag_spec`).
    """
    source = Path(source)
    suffix = source.suffix.lower()
    if suffix == ".csv":
        raw = pd.read_csv(source, low_memory=False)
    elif suffix in {".parquet", ".pq"}:
        raw = pd.read_parquet(source)
    else:
        raise ValueError("The historian export must be CSV or Parquet.")
    if raw.empty:
        raise ValueError("The historian export is empty.")
    if not columns:
        raise ValueError("No tags are mapped in the configuration.")
    # The same tag may serve two pieces of equipment (one exchanger's outlet is the next one's inlet).
    sources = sorted({s["source"] for s in columns.values()})
    ts_col = config.get("timestamp_column", "timestamp")
    if ts_col not in raw:
        raise ValueError(f"Timestamp column {ts_col!r} is missing; set timestamp_column if it has another name.")
    fmt = config.get("input_format")
    if fmt not in (None, "wide", "long"):
        raise ValueError("input_format must be wide or long.")
    long = fmt == "long" or (fmt is None and {"tag", "value"}.issubset(raw.columns))
    stamps = parse_time(raw[ts_col], config.get("input_timezone"))
    good = config.get("good_quality")
    if long:
        tag_col, val_col = config.get("tag_column", "tag"), config.get("value_column", "value")
        if tag_col not in raw or val_col not in raw:
            raise ValueError("Long-format data needs tag and value columns.")
        minutes = config.get("grid_seconds", 60 * config.get("grid_minutes", 0)) or None
        if not minutes:
            raise ValueError("Long-format input needs grid_minutes (or grid_seconds) for the time grid.")
        sub = pd.DataFrame({"timestamp": stamps, "source": raw[tag_col].astype(str), "value": raw[val_col]})
        qual = config.get("quality_column", "quality" if "quality" in raw else None)
        if qual:
            if not isinstance(good, list) or not good:
                raise ValueError("A quality column needs an explicit good_quality list in the config.")
            sub.loc[~raw[qual].isin(good).to_numpy(), "value"] = None
        sub = sub[sub["source"].isin(sources)]
        if sub.empty:
            raise ValueError("None of the mapped tags appear in the export.")
        sub["timestamp"] = sub["timestamp"].dt.floor(f"{int(minutes)}s")
        # The last value in each grid bucket. No interpolation or backfilling.
        sub = sub.sort_values("timestamp", kind="stable").drop_duplicates(["timestamp", "source"], keep="last")
        pivot = sub.pivot(index="timestamp", columns="source", values="value")
        grid = pd.date_range(pivot.index.min(), pivot.index.max(), freq=f"{int(minutes)}s")
        pivot = pivot.reindex(grid)
        out = pd.DataFrame({"timestamp": grid})
        for column, spec in columns.items():
            if spec["source"] not in pivot:
                raise ValueError(f"Tag {spec['source']} ({column}) does not appear in the export.")
            out[column] = _numeric(pivot[spec["source"]], spec, column).to_numpy()
    else:
        missing = [f"{s['source']} ({c})" for c, s in columns.items() if s["source"] not in raw]
        if missing:
            raise ValueError("Mapped tags missing from the export: " + ", ".join(missing))
        out = pd.DataFrame({"timestamp": stamps.to_numpy()})
        for column, spec in columns.items():
            out[column] = _numeric(raw[spec["source"]], spec, column).to_numpy()
        qual = config.get("quality_column")
        if qual:
            if qual not in raw or not isinstance(good, list) or not good:
                raise ValueError("quality_column needs to exist and needs a good_quality list.")
            bad = ~raw[qual].isin(good).to_numpy()
            for column in columns:
                out.loc[bad, column] = None
    out["timestamp"] = pd.to_datetime(out["timestamp"], utc=True)
    if out["timestamp"].duplicated().any():
        raise ValueError("Timestamps repeat after alignment. Export one row per timestamp.")
    return out.sort_values("timestamp").reset_index(drop=True)


def window_mask(times: pd.Series, windows: Any, name: str = "baseline_utc") -> pd.Series:
    """True inside any [start, end) window. Windows need explicit UTC offsets."""
    if windows is None:
        return pd.Series(False, index=times.index)
    if isinstance(windows, list) and len(windows) == 2 and all(isinstance(w, str) for w in windows):
        windows = [windows]
    mask = pd.Series(False, index=times.index)
    for window in windows:
        if not isinstance(window, list) or len(window) != 2:
            raise ValueError(f"{name} must be [start, end] or a list of them, with UTC offsets.")
        start, end = parse_time(pd.Series(window), None)
        if end <= start:
            raise ValueError(f"{name}: end must be later than start.")
        mask |= (times >= start) & (times < end)
    return mask
