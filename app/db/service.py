from typing import Self

from app.db.repository import BaseRepository


class BaseService[Repo: BaseRepository]:
    repository: Repo

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        self.repository.close()
