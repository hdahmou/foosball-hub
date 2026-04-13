from psycopg2.pool import SimpleConnectionPool

from app.db.repository import BaseRepository


class Repository(BaseRepository):
    def __init__(self, db_pool: SimpleConnectionPool):
        super().__init__(db_pool)

    def log_requested_resource(
        self,
        player_id: int | None,
        requested_ressource: str,
    ) -> int:
        cursor = self.cursor()
        try:
            cursor.execute(
                """
                INSERT INTO log_ressources_access (requested_ressource, fk_player)
                VALUES (%s, %s)
                RETURNING id
                """,
                (requested_ressource, player_id),
            )
            row_id = cursor.fetchone()[0]
            self.commit()
            return row_id
        finally:
            cursor.close()
