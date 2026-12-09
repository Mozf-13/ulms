"""Service layer: business rules BR-01 .. BR-06 live here."""


class ServiceError(Exception):
    """A business rule or validation failed. The message is safe to show to the user."""
