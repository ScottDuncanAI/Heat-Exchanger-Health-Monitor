import pandas as pd
import pytest

from hx_health.dataio import read_export, tag_spec, window_mask


def test_unit_conversion_must_be_explicit():
    with pytest.raises(ValueError, match="scale"):
        tag_spec({"source": "FT-305", "source_unit": "gpm"}, "hot_flow", "lb/h")
    spec = tag_spec({"source": "FT-305", "source_unit": "gpm", "scale": 500.4}, "hot_flow", "lb/h")
    assert spec["scale"] == 500.4
    assert tag_spec("TI-301", "hot_in_temp", "degF")["source_unit"] == "degF"


def test_offset_free_timestamps_need_a_timezone(tmp_path):
    p = tmp_path / "x.csv"
    pd.DataFrame({"timestamp": ["2025-03-01 00:00", "2025-03-01 01:00"], "TI-1": [1, 2]}).to_csv(p, index=False)
    cols = {"E.hot_in_temp": tag_spec("TI-1", "hot_in_temp", "degF")}
    with pytest.raises(ValueError, match="input_timezone"):
        read_export(p, {}, cols)
    out = read_export(p, {"input_timezone": "America/Chicago"}, cols)
    assert str(out["timestamp"].iloc[0]) == "2025-03-01 06:00:00+00:00"


def test_long_format_uses_last_value_per_bucket_without_filling(tmp_path):
    p = tmp_path / "long.csv"
    pd.DataFrame({"timestamp": ["2025-01-01T00:00:10Z", "2025-01-01T00:00:50Z", "2025-01-01T00:02:10Z"],
                  "tag": ["TI-1"] * 3, "value": [1.0, 2.0, 3.0]}).to_csv(p, index=False)
    out = read_export(p, {"grid_minutes": 1}, {"E.hot_in_temp": tag_spec("TI-1", "hot_in_temp", "degF")})
    assert out["E.hot_in_temp"].tolist()[0] == 2.0
    assert pd.isna(out["E.hot_in_temp"].tolist()[1])


def test_non_numeric_values_are_refused(tmp_path):
    p = tmp_path / "x.csv"
    pd.DataFrame({"timestamp": ["2025-01-01T00:00Z"], "TI-1": ["Bad"]}).to_csv(p, index=False)
    with pytest.raises(ValueError, match="Non-numeric"):
        read_export(p, {}, {"E.hot_in_temp": tag_spec("TI-1", "hot_in_temp", "degF")})


def test_window_mask_needs_offsets():
    t = pd.Series(pd.date_range("2025-01-01", periods=3, freq="D", tz="UTC"))
    assert window_mask(t, ["2025-01-01T00:00:00Z", "2025-01-02T00:00:00Z"]).tolist() == [True, False, False]
    with pytest.raises(ValueError):
        window_mask(t, ["2025-01-01", "2025-01-02"])
