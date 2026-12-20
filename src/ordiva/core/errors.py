"""Error types used by the Ordiva rule kernel."""


class OrdError(Exception):
    """Base class for errors that a scenario author can fix."""


class DslError(OrdError, ValueError):
    """A rule expression or module is malformed or exceeds a static limit."""


class ScenarioError(OrdError, ValueError):
    """A scenario file or scenario definition is malformed."""


class AppointmentError(OrdError, RuntimeError):
    """An invalid change was requested to the T1 bindings."""


class BudgetError(OrdError, RuntimeError):
    """A configured execution budget would be exceeded."""


class TemplateError(OrdError, ValueError):
    """A template-backed world definition is malformed."""


class WorldDataError(OrdError, ValueError):
    """Persisted world data is malformed or incompatible with its template."""


class RuleCallError(OrdError, ValueError):
    """A rule invocation is malformed (unknown rule, bad arguments or scope)."""
