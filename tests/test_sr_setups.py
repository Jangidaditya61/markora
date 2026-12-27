from app.levels import find_levels, sr_setups


def lv(price, strength=2, touches=2):
    return {"price": price, "zone": [price, price], "touches": touches, "strength": strength, "kind": "swing"}


def test_buy_and_sell_setups_use_nearest_levels():
    levels = {"supports": [lv(1590.0), lv(1580.0)], "resistances": [lv(1600.0), lv(1610.0)]}
    s = sr_setups(levels, atr=4.0, price=1595.0)
    b, sl = s["buy"], s["sell"]
    assert b["entry"] == 1590.0 and b["target"] == 1600.0 and b["stop"] < 1590.0
    assert sl["entry"] == 1600.0 and sl["target"] == 1590.0 and sl["stop"] > 1600.0
    assert b["stop"] == round(1590.0 - 0.3 * 4.0, 2)          # buffer = 0.3 ATR
    assert b["rr"] == round(10.0 / 1.2, 2)


def test_stop_uses_outer_edge_of_the_zone():
    levels = {"supports": [{**lv(1590.0), "zone": [1589.0, 1590.5]}], "resistances": [{**lv(1600.0), "zone": [1599.5, 1601.0]}]}
    s = sr_setups(levels, atr=4.0, price=1595.0)
    assert s["buy"]["stop"] == round(1589.0 - 1.2, 2) and s["sell"]["stop"] == round(1601.0 + 1.2, 2)


def test_no_setup_without_both_sides():
    assert sr_setups({"supports": [], "resistances": [lv(1600.0)]}, 4.0, 1595.0) == {"buy": None, "sell": None}
    assert sr_setups({"supports": [lv(1590.0)], "resistances": []}, 4.0, 1595.0) == {"buy": None, "sell": None}


def test_find_levels_includes_setups_that_make_sense():
    import numpy as np
    import pandas as pd
    rng = np.random.default_rng(3)
    close = 1500 + np.cumsum(rng.normal(0, 2, 220))
    df = pd.DataFrame({"open": close, "high": close + 2, "low": close - 2, "close": close, "volume": 1.0})
    price = float(close[-1])
    out = find_levels(df, atr=4.0, price=price)
    assert set(out["setups"]) == {"buy", "sell"}
    b = out["setups"]["buy"]
    if b:
        assert b["stop"] < b["entry"] < b["target"] and b["rr"] > 0
    s = out["setups"]["sell"]
    if s:
        assert s["target"] < s["entry"] < s["stop"]
