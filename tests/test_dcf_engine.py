import math

import pytest

from tools.dcf_engine import (
    compute_wacc,
    compute_beta,
    unlever_beta,
    relever_beta,
    terminal_ggm,
    terminal_exit_multiple,
    blend_terminal,
    discount_to_pv,
    equity_value,
    sensitivity_grid_ggm,
    sensitivity_grid_exit,
    EXIT_MULT_HAIRCUT,
)


def test_compute_wacc_capm():
    # equity 80%, debt 20%, beta 1.2, rf 4%, erp 5.5%, cost_debt 5%, tax 21%
    # cost_equity = 4 + 1.2 * 5.5 = 10.6
    # after_tax_kd = 5 * (1 - 0.21) = 3.95
    # wacc = 0.8 * 10.6 + 0.2 * 3.95 = 8.48 + 0.79 = 9.27
    wacc = compute_wacc(
        beta=1.2, rf=4.0, erp=5.5,
        cost_of_debt=5.0, tax_rate=0.21,
        weight_equity=0.8, weight_debt=0.2,
    )
    assert math.isclose(wacc, 9.27, rel_tol=1e-3)


def test_compute_wacc_uses_default_erp_5_5():
    wacc = compute_wacc(beta=1.0, rf=4.0,
                        cost_of_debt=5.0, tax_rate=0.21,
                        weight_equity=1.0, weight_debt=0.0)
    # cost_equity = 4 + 1.0 * 5.5 = 9.5; debt weight 0 → wacc = 9.5
    assert math.isclose(wacc, 9.5, rel_tol=1e-6)


def test_compute_beta_recovers_a_known_slope():
    # stock moves exactly 1.5x the market → beta 1.5, perfect fit
    market = [0.02, -0.01, 0.03, -0.02, 0.015, 0.00, -0.025]
    stock = [1.5 * m for m in market]
    out = compute_beta(stock, market)
    assert math.isclose(out["beta"], 1.5, rel_tol=1e-9)
    assert math.isclose(out["r_squared"], 1.0, rel_tol=1e-9)
    assert out["n"] == 7


def test_compute_beta_unit_beta_when_stock_tracks_market():
    market = [0.01, -0.02, 0.03, 0.00, -0.01]
    out = compute_beta(market, market)
    assert math.isclose(out["beta"], 1.0, rel_tol=1e-9)
    assert math.isclose(out["r_squared"], 1.0, rel_tol=1e-9)


def test_compute_beta_is_invariant_to_a_constant_alpha():
    # a pure constant offset (alpha) shifts the intercept, not the slope or fit
    market = [0.01, -0.02, 0.03, 0.00, -0.01]
    stock = [m + 0.005 for m in market]
    out = compute_beta(stock, market)
    assert math.isclose(out["beta"], 1.0, rel_tol=1e-9)
    assert math.isclose(out["r_squared"], 1.0, rel_tol=1e-9)


def test_compute_beta_rejects_length_mismatch():
    with pytest.raises(ValueError, match="equal length"):
        compute_beta([0.01, 0.02], [0.01])


def test_compute_beta_rejects_too_few_observations():
    with pytest.raises(ValueError, match="at least 2"):
        compute_beta([0.01], [0.01])


def test_compute_beta_rejects_zero_market_variance():
    with pytest.raises(ValueError, match="zero variance"):
        compute_beta([0.01, 0.02, 0.03], [0.01, 0.01, 0.01])


def test_compute_wacc_with_lease_tranche():
    # three tranches: equity 70%, corporate debt 20%, leases 10%
    # cost_equity = 4 + 1.2 * 5.5 = 10.6
    # after_tax_kd = 5 * (1 - 0.21) = 3.95; after_tax_lease = 6 * (1 - 0.21) = 4.74
    # wacc = 0.7 * 10.6 + 0.2 * 3.95 + 0.1 * 4.74 = 7.42 + 0.79 + 0.474 = 8.684
    wacc = compute_wacc(
        beta=1.2, rf=4.0, erp=5.5,
        cost_of_debt=5.0, tax_rate=0.21,
        weight_equity=0.7, weight_debt=0.2,
        weight_lease=0.1, cost_of_lease=6.0,
    )
    assert math.isclose(wacc, 8.684, rel_tol=1e-9)


def test_compute_wacc_lease_tranche_defaults_to_two_tranche():
    two = compute_wacc(beta=1.2, rf=4.0, cost_of_debt=5.0, tax_rate=0.21,
                       weight_equity=0.8, weight_debt=0.2)
    explicit_zero = compute_wacc(beta=1.2, rf=4.0, cost_of_debt=5.0, tax_rate=0.21,
                                 weight_equity=0.8, weight_debt=0.2,
                                 weight_lease=0.0, cost_of_lease=6.0)
    assert two == explicit_zero


def test_unlever_beta_hand_example():
    # βL = 1.20, D/E = 500/1000 = 0.5, t = 25%
    # factor = 1 + (1 - 0.25) * 0.5 = 1.375 → βU = 1.20 / 1.375 = 0.872727...
    beta_u = unlever_beta(levered_beta=1.20, debt=500, equity=1000, tax_rate=0.25)
    assert math.isclose(beta_u, 1.20 / 1.375, rel_tol=1e-9)


def test_relever_beta_hand_example():
    # βU = 0.80, D/E = 400/800 = 0.5, t = 20%
    # factor = 1 + (1 - 0.20) * 0.5 = 1.40 → βL = 0.80 * 1.40 = 1.12
    beta_l = relever_beta(unlevered_beta=0.80, debt=400, equity=800, tax_rate=0.20)
    assert math.isclose(beta_l, 1.12, rel_tol=1e-9)


@pytest.mark.parametrize("beta,debt,equity,tax_rate", [
    (1.344, 454.1, 8568.6, 0.16),   # near-unlevered target structure
    (0.95, 12000, 26000, 0.21),     # moderately levered peer
    (1.60, 3000, 900, 0.25),        # debt-heavy peer
    (0.72, 0, 5000, 0.21),          # zero debt
    (1.10, 750, 750, 0.0),          # D/E = 1, no tax shield
])
def test_unlever_relever_round_trip(beta, debt, equity, tax_rate):
    beta_u = unlever_beta(beta, debt, equity, tax_rate)
    assert math.isclose(relever_beta(beta_u, debt, equity, tax_rate), beta, rel_tol=1e-9)


def test_unlever_beta_zero_debt_is_identity():
    assert unlever_beta(1.25, debt=0, equity=1000, tax_rate=0.21) == 1.25
    # zero debt AND zero equity (no leverage at all) still passes through
    assert unlever_beta(1.25, debt=0, equity=0, tax_rate=0.21) == 1.25


def test_relever_beta_zero_debt_is_identity():
    assert relever_beta(0.85, debt=0, equity=1000, tax_rate=0.21) == 0.85


def test_unlever_beta_rejects_positive_debt_with_no_equity():
    with pytest.raises(ValueError, match="equity must be positive"):
        unlever_beta(1.2, debt=100, equity=0, tax_rate=0.21)


def test_relever_beta_rejects_negative_debt():
    with pytest.raises(ValueError, match="non-negative"):
        relever_beta(0.9, debt=-50, equity=1000, tax_rate=0.21)


def test_terminal_ggm_perpetuity_formula():
    # FCF_t = 100, g=2%, wacc=10% → TV = 100 * 1.02 / (0.10 - 0.02) = 1275
    tv = terminal_ggm(fcf_t=100, growth=2.0, wacc=10.0)
    assert math.isclose(tv, 1275, rel_tol=1e-6)


def test_terminal_ggm_caps_growth_at_min_rf_and_3pct():
    # rf=4%, requested g=5% → cap to min(4, 3) = 3
    tv = terminal_ggm(fcf_t=100, growth=5.0, wacc=10.0, rf=4.0)
    expected = 100 * 1.03 / (0.10 - 0.03)
    assert math.isclose(tv, expected, rel_tol=1e-6)


def test_terminal_exit_multiple_applies_haircut_by_default():
    # peer median EV/EBITDA = 20, haircut to 0.85 → 17. EBITDA_T=200 → TV=3400
    tv = terminal_exit_multiple(ebitda_t=200, peer_median_multiple=20)
    assert math.isclose(tv, 200 * 20 * EXIT_MULT_HAIRCUT)


def test_terminal_exit_multiple_caps_at_sector_p75():
    # peer median 30, p75 cap 22 → effective multiple = min(30 * haircut, 22) = 22
    tv = terminal_exit_multiple(ebitda_t=100, peer_median_multiple=30,
                                sector_p75_cap=22)
    assert math.isclose(tv, 100 * 22)


def test_blend_terminal_default_50_50():
    assert math.isclose(blend_terminal(ggm=100, exit_mult=200), 150)


def test_blend_terminal_custom_weight():
    assert math.isclose(blend_terminal(ggm=100, exit_mult=200, weight_ggm=0.7), 130)


def test_discount_to_pv_returns_explicit_terminal_and_ev():
    cashflows = [100, 110, 121]
    out = discount_to_pv(cashflows=cashflows, terminal=1000, wacc=10.0)
    expected_explicit = 100 / 1.1 + 110 / 1.1**2 + 121 / 1.1**3
    expected_terminal = 1000 / 1.1**3
    assert math.isclose(out["pv_explicit"], expected_explicit, rel_tol=1e-6)
    assert math.isclose(out["pv_terminal"], expected_terminal, rel_tol=1e-6)
    assert math.isclose(out["ev"], expected_explicit + expected_terminal, rel_tol=1e-6)


def test_equity_value_subtracts_net_debt_then_divides_by_shares():
    out = equity_value(ev=1000, net_debt=200, shares=10)
    assert math.isclose(out["equity_value"], 800)
    assert math.isclose(out["implied_price"], 80)


def test_sensitivity_grid_ggm_returns_2d_dict():
    grid = sensitivity_grid_ggm(
        wacc_axis=[8.0, 10.0, 12.0],
        growth_axis=[1.5, 2.5, 3.5],
        fcf_t=100,
    )
    assert (10.0, 2.5) in grid
    expected = 100 * 1.025 / (0.10 - 0.025)
    assert math.isclose(grid[(10.0, 2.5)], expected, rel_tol=1e-6)


def test_sensitivity_grid_exit_returns_2d_dict():
    grid = sensitivity_grid_exit(
        wacc_axis=[8.0, 10.0],
        multiple_axis=[15.0, 20.0],
        ebitda_t=100,
        explicit_pv=500,
        years_to_terminal=5,
        net_debt=0,
        shares=10,
    )
    assert (10.0, 20.0) in grid
    # implied price for (10%, 20x)
    tv = 100 * 20
    pv_tv = tv / (1.10 ** 5)
    ev = 500 + pv_tv
    expected_price = (ev - 0) / 10
    assert math.isclose(grid[(10.0, 20.0)], expected_price, rel_tol=1e-6)


def test_terminal_ggm_raises_when_wacc_not_above_growth():
    # WACC 9%, g 10% (after cap with no rf, g=min(10, 3)=3 — actually NOT triggered).
    # Need to bypass the cap: pass a growth value at or below the cap that still
    # exceeds wacc. With wacc=2 and growth=2.5 (capped to 2.5 since rf is None
    # and DEFAULT cap is 3), wacc still <= g.
    with pytest.raises(ValueError, match="WACC.*must exceed"):
        terminal_ggm(fcf_t=100, growth=2.5, wacc=2.0)


def test_equity_value_returns_nan_price_when_shares_zero_or_negative():
    out_zero = equity_value(ev=1000, net_debt=0, shares=0)
    assert math.isnan(out_zero["implied_price"])
    assert out_zero["equity_value"] == 1000

    out_neg = equity_value(ev=1000, net_debt=0, shares=-5)
    assert math.isnan(out_neg["implied_price"])
    assert out_neg["equity_value"] == 1000
