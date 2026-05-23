"""Unit tests for tools.options_engine — pure-Python options math."""
import math

import pytest

from tools.options_engine import (
    bs_gamma,
    gamma_flip_point,
    iv_history_banner,
    max_pain,
    select_iv_mode,
    strike_for_delta,
)


# ----- bs_gamma ---------------------------------------------------------------

def test_bs_gamma_atm_matches_closed_form():
    """ATM gamma at S=100, K=100, sigma=0.20, T=0.25, r=0.05 — hand-computed reference."""
    # d1 = (ln(1) + (r + 0.5*sigma^2) * T) / (sigma * sqrt(T))
    #    = (0 + (0.05 + 0.5*0.04) * 0.25) / (0.20 * 0.5)
    #    = 0.0175 / 0.10 = 0.175
    # phi(0.175) = 0.39298
    # gamma = 0.39298 / (100 * 0.20 * 0.5) = 0.039298
    g = bs_gamma(S=100.0, K=100.0, sigma=0.20, T=0.25, r=0.05)
    assert g == pytest.approx(0.039298, abs=1e-4)


def test_bs_gamma_otm_call_smaller_than_atm():
    g_atm = bs_gamma(S=100.0, K=100.0, sigma=0.30, T=0.5, r=0.05)
    g_otm = bs_gamma(S=100.0, K=120.0, sigma=0.30, T=0.5, r=0.05)
    assert g_otm < g_atm
    assert g_otm > 0


def test_bs_gamma_expired_returns_zero():
    """T <= 0 (expired) → gamma is 0, not NaN/inf."""
    assert bs_gamma(S=100.0, K=100.0, sigma=0.20, T=0.0, r=0.05) == 0.0
    assert bs_gamma(S=100.0, K=100.0, sigma=0.20, T=-0.01, r=0.05) == 0.0


def test_bs_gamma_zero_iv_returns_zero():
    """sigma <= 0 (stale tick) → gamma is 0, not div-by-zero."""
    assert bs_gamma(S=100.0, K=100.0, sigma=0.0, T=0.25, r=0.05) == 0.0


# ----- max_pain ---------------------------------------------------------------

def test_max_pain_balanced_chain_is_at_balance_point():
    """5 strikes, equal OI per side at each strike — max pain is at the symmetric center."""
    # Strikes: 90, 95, 100, 105, 110 — all OI=100 calls + 100 puts
    strikes = [90.0, 95.0, 100.0, 105.0, 110.0]
    call_oi = [100, 100, 100, 100, 100]
    put_oi = [100, 100, 100, 100, 100]
    assert max_pain(strikes, call_oi, put_oi) == 100.0


def test_max_pain_skewed_to_heavy_call_strike():
    """Heavy call OI at $105 — max pain is the strike minimizing aggregate writer payout."""
    strikes = [90.0, 95.0, 100.0, 105.0, 110.0]
    call_oi = [10, 10, 10, 1000, 10]   # heavy calls at 105
    put_oi = [10, 10, 10, 10, 10]
    # At settlement K=100 the 1000 calls at Ki=105 are OTM (max(0,100-105)=0) — writers pay
    # nothing on the heavy book. At K=105 those calls become ATM (still 0 intrinsic), but
    # the lighter strikes at 90/95/100 are all ITM for calls (adds 300 of call payout).
    # Put payout is symmetric and small. Net minimum writer payout is at K=100.
    assert max_pain(strikes, call_oi, put_oi) == 100.0


def test_max_pain_empty_chain_returns_none():
    assert max_pain([], [], []) is None


# ----- gamma_flip_point -------------------------------------------------------

def test_gamma_flip_point_finds_zero_crossing():
    """Strikes from $90-110; net GEX flips sign at $100. Expect ~100."""
    # Net GEX series: linearly increasing from -5 at K=90 to +5 at K=110
    strikes = [90.0, 95.0, 100.0, 105.0, 110.0]
    net_gex_per_strike = [-5.0, -2.5, 0.0, 2.5, 5.0]
    assert gamma_flip_point(strikes, net_gex_per_strike) == pytest.approx(100.0, abs=0.5)


def test_gamma_flip_point_all_positive_returns_lowest_strike():
    """All-positive net GEX — flip point sits at or below the lowest strike."""
    strikes = [90.0, 95.0, 100.0]
    net = [1.0, 1.5, 2.0]
    fp = gamma_flip_point(strikes, net)
    assert fp <= strikes[0]


def test_gamma_flip_point_all_negative_returns_highest_strike():
    """All-negative net GEX — flip point sits at or above the highest strike."""
    strikes = [90.0, 95.0, 100.0]
    net = [-1.0, -1.5, -2.0]
    fp = gamma_flip_point(strikes, net)
    assert fp >= strikes[-1]


# ----- strike_for_delta -------------------------------------------------------

def test_strike_for_delta_25dp_below_spot():
    """δ = -0.25 put strike sits BELOW spot."""
    K = strike_for_delta(
        S=100.0, sigma=0.30, T=0.0833, r=0.05, target_delta=-0.25, option_type="put",
    )
    assert K < 100.0
    assert K > 80.0


def test_strike_for_delta_25dc_above_spot():
    """δ = +0.25 call strike sits ABOVE spot."""
    K = strike_for_delta(
        S=100.0, sigma=0.30, T=0.0833, r=0.05, target_delta=0.25, option_type="call",
    )
    assert K > 100.0
    assert K < 120.0


def test_strike_for_delta_50d_is_near_atm():
    """δ ≈ ±0.50 is the ATM strike."""
    K = strike_for_delta(
        S=100.0, sigma=0.30, T=0.5, r=0.05, target_delta=0.50, option_type="call",
    )
    assert 95.0 < K < 110.0


# ----- select_iv_mode & iv_history_banner ------------------------------------

def test_select_iv_mode_proxy_below_60():
    assert select_iv_mode(0) == "proxy"
    assert select_iv_mode(59) == "proxy"


def test_select_iv_mode_hybrid_60_to_251():
    assert select_iv_mode(60) == "hybrid"
    assert select_iv_mode(251) == "hybrid"


def test_select_iv_mode_true_at_252_plus():
    assert select_iv_mode(252) == "true"
    assert select_iv_mode(500) == "true"


def test_iv_history_banner_depth_zero_emits_strong_warning():
    b = iv_history_banner(0)
    assert b is not None
    assert b["level"] == "warning"
    assert b["snapshot_days"] == 0
    assert "Day 1" in b["message"]


def test_iv_history_banner_partial_window_warning():
    b = iv_history_banner(7)
    assert b["level"] == "warning"
    assert "7 of 252" in b["message"]


def test_iv_history_banner_hybrid_is_informative():
    b = iv_history_banner(120)
    assert b["level"] == "info"
    assert "120 of 252" in b["message"]


def test_iv_history_banner_full_returns_none():
    assert iv_history_banner(252) is None
    assert iv_history_banner(400) is None


def test_strike_for_delta_bad_option_type_raises():
    with pytest.raises(ValueError, match="option_type"):
        strike_for_delta(S=100.0, sigma=0.30, T=0.25, r=0.05, target_delta=0.25, option_type="straddle")


def test_strike_for_delta_zero_sigma_raises():
    with pytest.raises(ValueError):
        strike_for_delta(S=100.0, sigma=0.0, T=0.25, r=0.05, target_delta=0.25, option_type="call")


def test_strike_for_delta_zero_T_raises():
    with pytest.raises(ValueError):
        strike_for_delta(S=100.0, sigma=0.30, T=0.0, r=0.05, target_delta=0.25, option_type="call")
