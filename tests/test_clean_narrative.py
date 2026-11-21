"""Unit tests for clean_narrative(). Inputs are real fragments found by profile_redactions.py
(complaint_id in the comment), shortened. Expected outputs encode the agreed rules:
  
  R1  year-visible dates (XX/XX/2025, XX/XX/24, XXXX/XXXX/2024, XX/XX/scrub>/2024) -> [DATE] 2025
  R2  year-hidden dates -> [DATE]. Month/day are XX/XX/ (98.9% of date-like tokens) or XXXX/XXXX/
      (~150); year part is exactly XXXX, year> or scrub>.
      X's glued before/after a date are a separate redaction -> R3. Evidence: the leading
      X-run before /XX/ is only ever 2 or 6 long (never 3-5), i.e. 6 = a 4-X redaction + XX.
  R3  any remaining run of X-tokens (space-separated or glued)                   -> one [REDACTED]
  SEPARATE (after R3): a space wherever a placeholder is glued to a letter, a digit or another
      placeholder ([DATE]2024, [DATE][DATE], contac[REDACTED]); ordinary punctuation (, . - /) stays attached
  R4  {$80.00} kept; {$XXXX} -> {$[REDACTED]}
  R5  '>' '<' and HTML are user content: untouched
  R6  keep paragraphs: literal backslash-n -> real newline; runs of spaces/tabs -> one space;
      spaces around newlines removed; 2+ newlines -> one blank line (\n\n); single \n kept; strip ends
  Order: R6_1 before SEPARATE (otherwise the n in a literal \\n looks like a letter
         and SEPARATE inserts a space that only R6_3 would remove);
         R1 before R2 (otherwise R2 turns XX/XX/scrub>/2024 into [DATE]/2024);
         R1, R2 before R3 (otherwise R3 eats the XXXX inside XX/XX/XXXX);
         SEPARATE after R1-R3 (it spaces the placeholders they produce).
  Numbering matches the R1-R6 constants in build_tables.py.
"""
import pytest

from complaint_agent.pipeline.build_tables import clean_narrative

CASES = [
    # --- R1 year-visible dates
    ("as of today XX/XX/2025. It is", "as of today [DATE] 2025. It is"),
    ("mobile deposit on XX/XX/24 to my", "mobile deposit on [DATE] 24 to my"),
    ("Wednesday XXXX/XXXX/2025. I do not", "Wednesday [DATE] 2025. I do not"),                           # 11559580
    ("University on XX/XX/scrub>/2024 and on", "University on [DATE] 2024 and on"),                     # 11547335
    ("on XX/XX/year>2024", "on [DATE] 2024"),                                                       # 11351206
    # --- R2 year-hidden dates
    ("filed a dispute on XX/XX/XXXX which until", "filed a dispute on [DATE] which until"),          # 67642 tokens
    ("a check for {$80.00} on XX/XX/year> with Key Bank", "a check for {$80.00} on [DATE] with Key Bank"),  # 11334680
    ("My card was used on XX/XX/scrub>XXXX  for fraud", "My card was used on [DATE] [REDACTED] for fraud"),  # 11873113
    ("authorized '' XXXXXX/XX/year> ).", "authorized '' [REDACTED] [DATE] )."),                        # redacted name glued to a date
    ("Between XX/XX/XXXX and XX/XX/year>, my", "Between [DATE] and [DATE], my"),                       # 23545416
    ("On XX/XX/XXXXXXXX XXXX I tried", "On [DATE] [REDACTED] I tried"),                                # X's glued after the year
    ("since XXXX/XXXX/XXXX the card", "since [DATE] the card"),                                         # 4-X month/day variant
    # --- R3 redaction runs
    ("I called XXXX XXXX XXXX and they", "I called [REDACTED] and they"),
    ("after XXXXXXXX XXXX XXXX submitted", "after [REDACTED] submitted"),                               # 17299508
    ("informed me to contacXXXX XXXXe ( my mobile", "informed me to contac [REDACTED] e ( my mobile"),  # glued both sides
    ("sent a letter on the XXXX, which", "sent a letter on the [REDACTED], which"),                    # punctuation stays attached
    ("I made a XXXX-night reservation", "I made a [REDACTED]-night reservation"),                      # numbers are redacted too
    ("since XX/XX/XXXXXX/XX/XXXX 2024", "since [DATE] [DATE] 2024"),                                      # 11405791
    # --- R4 amounts
    ("charging {$XXXX} late fees on a balance of {$XXXX}.", "charging {$[REDACTED]} late fees on a balance of {$[REDACTED]}."),
    ("only written for {$8.00}, not {$80.00}.", "only written for {$8.00}, not {$80.00}."),
    # --- R5 user content untouched
    ("making my card balance > {$6000.00} negative", "making my card balance > {$6000.00} negative"),
    ("without any valid reason. <<< I have", "without any valid reason. <<< I have"),
    # --- R6 whitespace / literal \n
    ("Acct # XXXX\\nAfter threat of complaint", "Acct # [REDACTED]\nAfter threat of complaint"),
    ("first   para.  \n\n\n  second\tpara.\nsame para.  ", "first para.\n\nsecond para.\nsame para."),
]


@pytest.mark.parametrize("raw, expected", CASES)
def test_rules(raw, expected):
    assert clean_narrative(raw) == expected


def test_none_passthrough():
    assert clean_narrative(None) is None


def test_idempotent():
    for raw, _ in CASES:
        once = clean_narrative(raw)
        assert clean_narrative(once) == once


def test_no_artefacts_left():
    text = clean_narrative("On XX/XX/year> and XX/XX/scrub> XXXX XXXXXXXX contacXXXX")
    for artefact in ("XX", "year>", "scrub>"):
        assert artefact not in text
