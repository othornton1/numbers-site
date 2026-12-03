class ServiceError(Exception):
    """An error with an HTTP status that is safe to show to the user. `extra` fields are merged into the JSON body."""
    def __init__(self, status: int, message: str, details=None, extra: dict | None = None):
        super().__init__(message)
        self.status, self.message, self.details, self.extra = status, message, details, extra or {}
