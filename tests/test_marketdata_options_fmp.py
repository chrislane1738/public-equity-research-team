"""FMP /stable has no options endpoints (verified 2026-05-20). The adapter
raises NotImplementedError explicitly so the call-site is unambiguous."""
import pytest

from tools.marketdata.fmp import FmpClient


def test_fmp_get_option_expiries_raises():
    c = FmpClient(api_key="dummy", cache_dir="/tmp/fmp_cache")
    with pytest.raises(NotImplementedError, match="FMP /stable does not provide options"):
        c.get_option_expiries("AAPL")


def test_fmp_get_option_chain_raises():
    c = FmpClient(api_key="dummy", cache_dir="/tmp/fmp_cache")
    with pytest.raises(NotImplementedError, match="FMP /stable does not provide options"):
        c.get_option_chain("AAPL", "2026-05-29")


def test_fmp_snapshot_option_chain_raises():
    c = FmpClient(api_key="dummy", cache_dir="/tmp/fmp_cache")
    with pytest.raises(NotImplementedError, match="FMP /stable does not provide options"):
        c.snapshot_option_chain("AAPL")


def test_fmp_read_option_snapshots_raises():
    c = FmpClient(api_key="dummy", cache_dir="/tmp/fmp_cache")
    with pytest.raises(NotImplementedError, match="FMP /stable does not provide options"):
        c.read_option_snapshots("AAPL")
