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
