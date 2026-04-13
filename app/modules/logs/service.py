from psycopg2.pool import SimpleConnectionPool

from app.modules.logs.repository import Repository


class Service:
    def __init__(self, db_pool: SimpleConnectionPool):
        self.repository = Repository(db_pool)

    def close(self) -> None:
        self.repository.close()

    def log_requested_resource(
        self,
        player_id: int | None,
        requested_ressource: str,
    ) -> int:
        return self.repository.log_requested_resource(
            player_id=player_id,
            requested_ressource=requested_ressource,
        )
