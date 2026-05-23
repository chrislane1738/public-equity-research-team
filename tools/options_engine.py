"""Pure-Python options math for the options-flow skill.

No I/O, no network — just the math. The skill orchestrates pulls (via
MarketData) and rendering (via charts); this module is the deterministic
numeric core.

All functions are total: invalid inputs (T<=0, sigma<=0) return 0.0
rather than raising, so the skill can sum across a noisy chain without
guarding every contract.
"""
from __future__ import annotations

import math


# Standard-normal PDF — inlined to avoid a scipy dependency at hot-loop time.
def _phi(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_gamma(S: float, K: float, sigma: float, T: float, r: float, q: float = 0.0) -> float:
    """Black-Scholes gamma for a European option (calls and puts share gamma).

    Args:
      S: spot price of underlying.
      K: strike price.
      sigma: implied volatility, in decimal (0.30 == 30%).
      T: time to expiry, in years.
      r: risk-free rate, in decimal.
      q: continuous dividend yield, in decimal. Defaults to 0.

    Returns:
      Gamma per share (units: 1 / dollar). Returns 0.0 for T<=0 or sigma<=0.
    """
    if T <= 0.0 or sigma <= 0.0 or S <= 0.0 or K <= 0.0:
        return 0.0
    sqrt_t = math.sqrt(T)
    d1 = (math.log(S / K) + (r - q + 0.5 * sigma * sigma) * T) / (sigma * sqrt_t)
    return math.exp(-q * T) * _phi(d1) / (S * sigma * sqrt_t)


def max_pain(strikes: list[float], call_oi: list[int], put_oi: list[int]) -> float | None:
    """Strike that minimizes aggregate intrinsic-value payout to option holders.

    For each candidate strike K in the chain, compute the total writer payout
    if expiry settles at K:
        payout(K) = Σ_i [ call_OI_i * max(0, K − K_i)
                        + put_OI_i  * max(0, K_i − K) ]
    Max pain = argmin_K payout(K).

    Args:
      strikes: list of strike prices (matched index across calls/puts).
      call_oi: list of call open-interest values, same length as strikes.
      put_oi:  list of put open-interest values, same length as strikes.

    Returns:
      The strike with minimum aggregate writer payout, or None if the chain
      is empty.
    """
    if not strikes:
        return None
    if len(call_oi) != len(strikes) or len(put_oi) != len(strikes):
        raise ValueError("strikes / call_oi / put_oi must be same length")
    best_K, best_payout = strikes[0], float("inf")
    # O(n²) — acceptable for option chains (typically < 200 strikes per ticker).
    for K in strikes:
        payout = 0.0
        for Ki, c, p in zip(strikes, call_oi, put_oi):
            payout += c * max(0.0, K - Ki) + p * max(0.0, Ki - K)
        if payout < best_payout:
            best_K, best_payout = K, payout
    return best_K


# Sentinel offset for the "flip is outside the chain" case — smaller than any realistic
# tick size in single-name options ($0.50 strikes are common on cheap names; $0.01 is
# unambiguously a sentinel, not a real strike).
_OUT_OF_CHAIN_SENTINEL = 0.01


def gamma_flip_point(strikes: list[float], net_gex_per_strike: list[float]) -> float:
    """Strike at which per-strike net dealer gamma crosses zero.

    Semantic: this returns the strike at which **per-strike net dealer gamma**
    (net_gex_per_strike) crosses zero, NOT the strike at which cumulative dealer
    gamma crosses zero.  The two interpretations exist in the literature; this
    implementation chose per-strike for visual consistency with the bar-chart
    presentation in the section.md output.

    Implementation:
      1. Walk strikes in ascending order.
      2. For each adjacent pair (strikes[i-1], strikes[i]), check whether
         net_gex_per_strike[i-1] and net_gex_per_strike[i] have opposite signs.
      3. When opposite signs are found, linearly interpolate between the two
         strikes to find the per-strike GEX zero-crossing.
      4. When all values share the same sign, return a sentinel just outside the
         chain bounds: one tick below the lowest strike if all-positive (flip is
         conceptually below the observed chain), or one tick above the highest
         strike if all-negative (flip is above the chain).

    **Caller note — filter to economically relevant strikes first.**
    Real option chains contain deep-ITM LEAPS and far-OTM contracts at strikes
    many standard deviations from spot.  These illiquid contracts carry small
    but non-zero GEX whose sign may flip near a deep-OTM strike well before the
    economically meaningful crossing occurs near the market.  Because this
    function returns the *first* sign change found (walking low→high), callers
    should pre-filter `strikes` to a tight band around spot (e.g. ±30% of
    current spot price) to ensure the returned flip point is actionable.  The
    options-flow skill uses a ±30% filter before calling this function.

    Args:
      strikes: list of strikes, NOT required to be pre-sorted.  Pass only the
        near-market subset (±30% of spot) to get a meaningful flip point.
      net_gex_per_strike: net GEX (calls minus puts, dealer convention) per strike,
        matched-index with strikes.

    Returns:
      The interpolated strike at the per-strike GEX sign change, in dollars.
      Returns a sentinel value (_OUT_OF_CHAIN_SENTINEL below/above the chain
      extremes) when no sign change exists within the observed strikes.
    """
    if not strikes or len(strikes) != len(net_gex_per_strike):
        raise ValueError("strikes and net_gex_per_strike must be same non-zero length")

    # Sort by strike ascending so the cumulative-from-the-bottom walk is well-defined.
    pairs = sorted(zip(strikes, net_gex_per_strike), key=lambda p: p[0])
    sorted_strikes = [k for k, _ in pairs]
    sorted_gex = [g for _, g in pairs]

    # If every per-strike value is positive, flip is "below the chain".
    if all(g >= 0 for g in sorted_gex):
        return sorted_strikes[0] - _OUT_OF_CHAIN_SENTINEL  # sentinel: flip below the chain
    if all(g <= 0 for g in sorted_gex):
        return sorted_strikes[-1] + _OUT_OF_CHAIN_SENTINEL  # sentinel: flip above the chain

    # Walk adjacent per-strike pairs to find the sign change, then linearly interpolate.
    for i in range(1, len(sorted_strikes)):
        g_prev = sorted_gex[i - 1]
        g_curr = sorted_gex[i]
        K_prev = sorted_strikes[i - 1]
        K_curr = sorted_strikes[i]
        if (g_prev < 0 and g_curr >= 0) or (g_prev > 0 and g_curr <= 0):
            # Solve g_prev + t * (g_curr - g_prev) = 0  →  t = -g_prev / (g_curr - g_prev)
            dg = g_curr - g_prev
            t = -g_prev / dg if dg != 0 else 0.0
            return K_prev + t * (K_curr - K_prev)
    # No adjacent sign change — fall back to the strike where |gex| is minimum.
    return sorted_strikes[min(range(len(sorted_gex)), key=lambda i: abs(sorted_gex[i]))]


# Acklam's inverse-normal approximation — adequate for delta-targeting.
def _inv_norm_cdf(p: float) -> float:
    """Inverse standard-normal CDF via Acklam's rational approximation.

    Max error ~1.15e-9 for p in (0, 1). Sufficient for 25-delta strike picking.
    """
    if not (0.0 < p < 1.0):
        raise ValueError("p must be in (0, 1)")
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    p_low, p_high = 0.02425, 1 - 0.02425
    if p < p_low:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p > p_high:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    q = p - 0.5
    r2 = q * q
    return (((((a[0] * r2 + a[1]) * r2 + a[2]) * r2 + a[3]) * r2 + a[4]) * r2 + a[5]) * q / \
           (((((b[0] * r2 + b[1]) * r2 + b[2]) * r2 + b[3]) * r2 + b[4]) * r2 + 1)


def strike_for_delta(
    S: float,
    sigma: float,
    T: float,
    r: float,
    target_delta: float,
    option_type: str,
    q: float = 0.0,
) -> float:
    """Strike that produces the given Black-Scholes delta — closed form.

    For a call: delta = exp(-q*T) * N(d1)         →  N(d1) = delta * exp(q*T)
    For a put:  delta = -exp(-q*T) * N(-d1)       →  N(-d1) = -delta * exp(q*T)
    Either way, invert via inverse-normal to get d1, then solve for K:
        K = S * exp((r - q + 0.5*sigma^2) * T - d1 * sigma * sqrt(T))

    Args:
      S, sigma, T, r, q: standard Black-Scholes inputs.
      target_delta: target delta — typically +0.25 (25-delta call) or -0.25 (25-delta put).
      option_type: "call" or "put".

    Returns:
      The strike K that produces the target delta. The caller can pick the
      nearest available strike from the chain.
    """
    if option_type not in ("call", "put"):
        raise ValueError("option_type must be 'call' or 'put'")
    if sigma <= 0 or T <= 0 or S <= 0:
        raise ValueError("sigma, T, S must all be positive")

    e_qT = math.exp(q * T)
    if option_type == "call":
        # call delta = e^(-qT) * N(d1)  →  N(d1) = delta * e^(qT)
        n_d1 = target_delta * e_qT
    else:
        # put delta = -e^(-qT) * N(-d1)  →  N(-d1) = -delta * e^(qT)
        # N(d1) = 1 - N(-d1) = 1 - (-delta * e^(qT)) = 1 + delta * e^(qT)
        n_d1 = 1.0 + target_delta * e_qT

    # Clamp to (0, 1) — delta inputs outside (0,1)/(−1,0) are user errors but
    # we tolerate by clamping rather than raising.
    n_d1 = min(0.999, max(0.001, n_d1))

    # Inverse standard-normal — Acklam's rational approximation.
    d1 = _inv_norm_cdf(n_d1)
    K = S * math.exp((r - q + 0.5 * sigma * sigma) * T - d1 * sigma * math.sqrt(T))
    return K


def select_iv_mode(snapshot_days: int) -> str:
    """Map snapshot-history depth to the IV-richness reporting mode.

    < 60   → 'proxy'   — IV/RV ratio + 252d RV-distribution rank
    60–251 → 'hybrid'  — proxy ratio + partial-window IV percentile
    ≥ 252  → 'true'    — full 252-day IV rank + percentile
    """
    if snapshot_days < 60:
        return "proxy"
    if snapshot_days < 252:
        return "hybrid"
    return "true"


def iv_history_banner(snapshot_days: int) -> dict[str, str | int] | None:
    """Banner block to render under the lede when IV history is sparse.

    Returns None when snapshot_days >= 252 (true IV rank is live; no banner).
    """
    if snapshot_days >= 252:
        return None
    if snapshot_days == 0:
        return {
            "level": "warning",
            "snapshot_days": 0,
            "message": (
                "Day 1 of snapshot history — IV rank unavailable today. "
                "Reporting IV/RV ratio (current 30d ATM IV vs trailing 30d "
                "realized vol) as a directional proxy. True 252-day IV rank "
                "activates at day 252 of snapshot history."
            ),
        }
    if snapshot_days < 60:
        return {
            "level": "warning",
            "snapshot_days": snapshot_days,
            "message": (
                f"IV-history proxy mode — {snapshot_days} of 252 snapshot days "
                f"accumulated. Reporting IV/RV ratio percentile, not true IV rank."
            ),
        }
    return {
        "level": "info",
        "snapshot_days": snapshot_days,
        "message": (
            f"IV-history hybrid mode — {snapshot_days} of 252 snapshot days. "
            f"Reporting both proxy ratio and partial-window percentile."
        ),
    }
