from datetime import datetime, timezone

import indicators as ind


def bar(i, o, h, l, c, v=0, t0=1_700_000_000):
    return {"time": datetime.fromtimestamp(t0 + 900 * i, timezone.utc), "open": o, "high": h, "low": l, "close": c, "volume": v}


def test_kalman_smooths_and_follows_without_lag_blowup():
    xs = [100 + (1 if i % 2 else -1) for i in range(60)]                 # noisy flat series
    k = ind.kalman(xs)
    assert len(k) == 60 and max(k[20:]) - min(k[20:]) < max(xs) - min(xs)
    ramp = ind.kalman([float(i) for i in range(100)])
    assert abs(ramp[-1] - 99) < 8                                        # follows a trend closely
    assert ind.kalman([]) == [] and ind.kalman([5.0]) == [5.0]


def test_kalman_stretch_flags_an_overextended_close():
    flat = [bar(i, 100, 100.6, 99.4, 100 + (0.2 if i % 2 else -0.2)) for i in range(60)]
    s0 = ind.kalman_stretch(flat)
    assert s0 and abs(s0[0]) < 1.0
    spike = flat[:-1] + [bar(59, 100, 106, 100, 105.5)]
    s1 = ind.kalman_stretch(spike)
    assert s1 and s1[0] > ind.STRETCH_ATR
    assert ind.kalman_stretch(flat[:10]) is None


def test_vwap_bands_and_z_score():
    rows = [bar(i, 100, 101, 99, 100 + (i % 3 - 1) * 0.5, v=100) for i in range(30)]
    t0 = int(rows[0]["time"].timestamp())
    vb = ind.vwap_bands(rows, t0)
    assert vb and vb["weighted"] and vb["m2"] < vb["m1"] < vb["vwap"] < vb["p1"] < vb["p2"] and vb["z"] > 0
    rows[-1] = bar(29, 100, 110, 100, 109, v=100)
    assert ind.vwap_bands(rows, t0)["z"] > 2
    assert ind.vwap_bands(rows[:3], t0) is None
    nov = [bar(i, 100, 101, 99, 100 + (i % 3 - 1) * 0.5) for i in range(30)]
    assert ind.vwap_bands(nov, t0)["weighted"] is False


def test_rvol_and_absorption_need_real_volume():
    rows = [bar(i, 100, 101, 99, 100.5, v=100) for i in range(30)]
    assert ind.rvol(rows) == 1.0
    rows[-1] = bar(29, 100, 102, 98, 100.3, v=300)                       # 3x volume, body 0.3 of a 4-wide range = 7.5%
    ab = ind.absorption(rows)
    assert ab["rvol"] == 3.0 and ab["absorbed"] is True
    rows[-1] = bar(29, 98, 102, 98, 102, v=300)                          # 3x volume but a full-body candle: not absorption
    assert ind.absorption(rows)["absorbed"] is False
    nov = [bar(i, 100, 101, 99, 100.5) for i in range(30)]
    assert ind.rvol(nov) is None and ind.absorption(nov) is None


def test_quant_view_never_raises_and_leaves_missing_data_as_none():
    q = ind.quant_view([], [], "XAUUSD", 1_700_000_000, "buy")
    assert set(q) >= {"stretch", "vwap_z", "rvol", "absorbed", "adx"} and q["stretch"] is None and q["rvol"] is None
    rows = [bar(i, 100, 100.6, 99.4, 100 + (0.2 if i % 2 else -0.2)) for i in range(80)]
    q = ind.quant_view(rows, rows, "XAUUSD", int(rows[-1]["time"].timestamp()), "buy")
    assert q["stretch"] is not None and q["adx"] is not None
