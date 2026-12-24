"""Domain exceptions for the statistical engine."""


class ExperimentIQError(Exception):
    """Base error for engine failures."""


class ValidationError(ExperimentIQError):
    """Raised when inputs fail scientific or schema validation."""


class DataQualityError(ExperimentIQError):
    """Raised when a critical data-quality check blocks analysis."""


class InsufficientDataError(ExperimentIQError):
    """Raised when a method cannot be applied to the available sample."""
