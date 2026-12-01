"""intheloop ("In the Loop"): enforced approval, scenario coverage, and audit ledger for coding harnesses."""

__version__ = "2.0.0"

SUPPORTED_HARNESSES = ("opencode", "claude")


class UsageError(Exception):
    """User-facing error printed cleanly without a traceback."""
