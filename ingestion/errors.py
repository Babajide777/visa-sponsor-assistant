class UpdateError(Exception):
    """The update couldn't finish. The live data is unchanged."""


class RejectedError(UpdateError):
    """The new data looks wrong, so it wasn't used. The live data is unchanged."""
