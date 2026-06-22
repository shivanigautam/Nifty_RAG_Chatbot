"""Wrapper around the maintained `nse` library (BennyThadikaran/NseIndiaApi).

Why a library instead of our own session: NSE sits behind Akamai bot protection and
changes its cookie/endpoint requirements often (e.g. the option chain moved to the
`option-chain-v3` endpoint). The `nse` library tracks those changes, manages cookies
in a file, and rate-limits requests, so it keeps working where a hand-rolled session
returns 404.

Install with:  pip install "nse[local]"
"""
import logging
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_nse():
    """Return a singleton NSE client. Cookies are cached under data/nse/."""
    from nse import NSE  # imported lazily so the app loads even before install

    folder = Path("data") / "nse"
    folder.mkdir(parents=True, exist_ok=True)
    logger.info("Initialising NSE client (cookie store: %s)", folder)
    return NSE(download_folder=folder)