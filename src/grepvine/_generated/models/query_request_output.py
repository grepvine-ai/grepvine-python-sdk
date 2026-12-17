from enum import StrEnum


class QueryRequestOutput(StrEnum):
    COUNT = "count"
    DOCUMENTS = "documents"
    MATCHES = "matches"

    def __str__(self) -> str:
        return str(self.value)
