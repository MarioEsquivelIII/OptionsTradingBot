"""OptionPilot — AI-assisted options research & paper-trading platform.

The application starts and stays in PAPER mode. Live execution is disabled by
default and can only be reached via an explicit, audited, multi-step promotion
flow. See ``docs/`` and the package boundaries:

* ``trading_domain`` / ``risk_engine`` — pure, deterministic safety core.
* ``optionpilot.*`` — I/O, persistence, services, API, AI (advisory only).
"""

from __future__ import annotations

__version__ = "0.1.0"
__product_name__ = "OptionPilot"
