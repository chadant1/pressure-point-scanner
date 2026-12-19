from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ..config import ScanSettings
from ..flag import Flag
from ..pattern import Setup


@dataclass
class AppState:
    settings: ScanSettings
    demo: bool = False
    universe_name: str = ""
    prices: dict[str, pd.DataFrame] = field(default_factory=dict)
    sectors: dict[str, str] = field(default_factory=dict)
    setups: list[Setup] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    patterns: dict = field(default_factory=dict)  # kind -> [Pattern] (pennant, wedge, triangles, cup, ihs, double)
    setups_body: list[Setup] = field(default_factory=list)  # same scan on candle bodies (no wicks)
    flags_body: list[Flag] = field(default_factory=list)
    etf_prices: dict[str, pd.DataFrame] = field(default_factory=dict)
    sector_table: pd.DataFrame | None = None

    def adr_ok(self, adr: float) -> bool:
        from ..config import adr_passes
        return adr_passes(self.settings, adr)
