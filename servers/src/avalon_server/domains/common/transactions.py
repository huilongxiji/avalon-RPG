"""Return an expected domain rejection while rolling back the transaction."""


class Rollback(Exception):
    def __init__(self, result: object) -> None:
        super().__init__("rollback")
        self.result = result
