"""Building blocks for the rule examples: one valid risk and the paths it lives at."""

from bearing_register.yamlio.loader import MAX_BYTES

RISK_PATH = "risks/R-0001-stolen-password.yaml"
RISK = """\
id: R-0001
type: threat
status: identified
title: Attacker signs in with a stolen password
what_could_happen: "Because staff reuse passwords, an attacker could sign in to the admin console."
owner: security
likelihood: moderate
impact: high
horizon_months: 12
created: 2026-12-02
"""
BEARING = "mode: live\n"
# One byte over the size cap, so the file is refused before it is parsed.
OVERSIZE = "title: " + "a" * MAX_BYTES + "\n"


def risk_with(extra: str = "", *, drop: str = "") -> str:
    """The valid risk with one line removed and `extra` appended."""
    text = RISK.replace(drop, "", 1) if drop else RISK
    return text + extra
