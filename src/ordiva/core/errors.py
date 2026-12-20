"""Error types used by the Ordiva rule kernel."""


class OrdError(Exception):
    """Base class for errors that a template author can fix."""


class TemplateError(OrdError, ValueError):
    """A template-backed world definition is malformed."""


class WorldDataError(OrdError, ValueError):
    """Persisted world data is malformed or incompatible with its template."""


class RuleCallError(OrdError, ValueError):
    """A rule invocation is malformed (unknown rule, bad arguments or scope)."""
