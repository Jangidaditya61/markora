import numpy as np
import pandas as pd

from app.levels import find_levels, trade_notes


def make_df(highs, lows):
    n = len(highs)
    mid = (np.array(highs) + np.array(lows)) / 2
    return pd.DataFrame({"open_time": range(n), "open": mid, "high": highs, "low": lows, "close": mid, "volume": [1.0] * n})


def bouncy_df():
    """Price oscillates between ~100 (floor) and ~110 (ceiling) with repeated touches, ending at 105."""
    highs, lows = [], []
    for i in range(80):
        phase = i % 10
        c = 100 + abs(5 - phase) * 2  # 110 -> 100 -> 110 triangle wave
        highs.append(c + 0.5)
        lows.append(c - 0.5)
    highs[-1], lows[-1] = 105.5, 104.5  # live candle near the middle
    return make_df(highs, lows)


def test_finds_floor_and_ceiling_with_multiple_touches():
    lv = find_levels(bouncy_df(), atr=2.0, price=105.0)
    s, r = lv["supports"][0], lv["resistances"][0]
    assert 99 <= s["price"] <= 101.5 and s["touches"] >= 3 and s["strength"] >= 2
    assert 108.5 <= r["price"] <= 111 and r["touches"] >= 3
    assert all(x["price"] < 105 for x in lv["supports"]) and all(x["price"] > 105 for x in lv["resistances"])
    assert lv["supports"][0]["dist"] < 0 < lv["resistances"][0]["dist"]


def test_levels_sorted_nearest_first_and_capped():
    lv = find_levels(bouncy_df(), atr=2.0, price=105.0, max_each=2)
    assert len(lv["supports"]) <= 2 and len(lv["resistances"]) <= 2
    d = [abs(x["dist"]) for x in lv["supports"]]
    assert d == sorted(d)


def test_live_candle_is_ignored_for_swings():
    df = bouncy_df()
    df.loc[df.index[-1], "high"] = 500.0  # absurd spike on the forming candle
    lv = find_levels(df, atr=2.0, price=105.0)
    assert all(x["price"] < 200 for x in lv["resistances"])


def test_trade_notes_flag_blocking_resistance_and_open_stop():
    lv = {"supports": [], "resistances": [{"price": 106.0, "strength": 3, "touches": 5, "zone": [106, 106], "kind": "swing", "dist": 1, "dist_atr": .5}]}
    n = trade_notes("LONG", 105.0, 110.0, 100.0, lv)
    assert "Resistance 106.00" in n[0] and "before your target" in n[0]
    assert "open space" in n[1]


def test_trade_notes_clear_path_and_protected_stop():
    lv = {"supports": [{"price": 103.0, "strength": 2, "touches": 3, "zone": [103, 103], "kind": "swing", "dist": -2, "dist_atr": -1}],
          "resistances": []}
    n = trade_notes("LONG", 105.0, 110.0, 100.0, lv)
    assert "path looks clear" in n[0] and "Support 103.00" in n[1]


def test_trade_notes_short_mirrors_long():
    lv = {"supports": [{"price": 102.0, "strength": 1, "touches": 2, "zone": [102, 102], "kind": "swing", "dist": -3, "dist_atr": -1}],
          "resistances": [{"price": 107.0, "strength": 2, "touches": 3, "zone": [107, 107], "kind": "swing", "dist": 2, "dist_atr": 1}]}
    n = trade_notes("SHORT", 105.0, 100.0, 110.0, lv)
    assert "Support 102.00" in n[0] and "Resistance 107.00" in n[1]


def test_trade_notes_without_levels():
    assert trade_notes("LONG", 1, 2, 0.5, None) == []
