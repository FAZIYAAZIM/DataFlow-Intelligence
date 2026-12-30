
class DataFlowException(Exception):
    """
    Base exception for DataFlow Intelligence.
    """

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        error_code: str = "APPLICATION_ERROR"
    ):
        self.message = message
        self.status_code = status_code
        self.error_code = error_code

        super().__init__(message)


class ResourceNotFoundException(DataFlowException):

    def __init__(self, message: str = "Resource not found"):
        super().__init__(
            message=message,
            status_code=404,
            error_code="RESOURCE_NOT_FOUND"
        )


class DataValidationException(DataFlowException):

    def __init__(self, message: str = "Invalid data provided"):
        super().__init__(
            message=message,
            status_code=422,
            error_code="DATA_VALIDATION_ERROR"
        )

