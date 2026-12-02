from enum import StrEnum


class SearchFrom(StrEnum):
    FRONTMATTER = "frontmatter"
    START = "start"

    def __str__(self) -> str:
        return str(self.value)
