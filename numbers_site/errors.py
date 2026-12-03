class ServiceError(Exception):
    """An error with an HTTP status that is safe to show to the user."""
    def __init__(self, status: int, message: str, details=None):
        super().__init__(message)
        self.status, self.message, self.details = status, message, details
