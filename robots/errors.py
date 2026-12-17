"""Error taxonomy. The worker decides retry vs. stop purely from the class of the error."""


class RobotError(Exception):
    """Base class. `retryable` drives the queue: retry with backoff, or stop and ask a human."""

    retryable = True


class SessionExpired(RobotError):
    """The ERP bounced us to the login page. Re-login and look again before writing again."""


class ErpBusy(RobotError):
    """Transient ERP error page (locks, page expired). Nothing was written."""


class ErpTimeout(RobotError):
    """The ERP did not answer in time. The write MAY have happened: look before retrying."""


class ErpValidationError(RobotError):
    """The ERP rejected the data. Retrying the same data cannot help."""

    retryable = False

    def __init__(self, messages: list[str]) -> None:
        super().__init__("; ".join(messages))
        self.messages = messages


class VerificationFailed(RobotError):
    """Read-back still differs from what we entered after a correction attempt."""

    retryable = False


class DuplicateRecords(RobotError):
    """More than one ERP record carries our idempotency key: a human must merge them."""

    retryable = False


class LoginFailed(RobotError):
    retryable = False
