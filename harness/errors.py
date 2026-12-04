class UsageError(Exception):
    pass


class SystemFailure(Exception):

    def __init__(self, kind, message, seconds=0.0):
        Exception.__init__(self, message)
        self.kind = kind
        self.message = message
        self.seconds = seconds
