"""Framework identifiers the schema checks by pattern or by list (R82, R87).

Identifiers only: no names or text of any framework ship here (R85). NIST CSF 2.0 category
IDs are the taxonomy's anchors; ATT&CK technique IDs and OWASP Top 10 IDs are checked by
shape, never against a list.
"""

import re

# The 22 NIST CSF 2.0 category IDs.
CSF_CATEGORY_IDS = frozenset(
    {
        "GV.OC",
        "GV.RM",
        "GV.RR",
        "GV.PO",
        "GV.OV",
        "GV.SC",
        "ID.AM",
        "ID.RA",
        "ID.IM",
        "PR.AA",
        "PR.AT",
        "PR.DS",
        "PR.PS",
        "PR.IR",
        "DE.CM",
        "DE.AE",
        "RS.MA",
        "RS.AN",
        "RS.CO",
        "RS.MI",
        "RC.RP",
        "RC.CO",
    }
)

# T plus four digits, then an optional dot and three digits for a sub-technique. [0-9], not
# \d, because \d also matches digits from other scripts. Use with fullmatch.
ATTACK_PATTERN = re.compile(r"T[0-9]{4}(?:\.[0-9]{3})?")

# A plus two digits, a colon and a four-digit year. Use with fullmatch.
OWASP_PATTERN = re.compile(r"A[0-9]{2}:[0-9]{4}")
