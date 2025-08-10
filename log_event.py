def log_requested_ressource(player_id: int|None, requested_ressource: str, db_pool) -> int:
    """
    Log a game message into the history table and return the inserted row's ID.
    
    Args:
        player_id: The ID of the player
        requested_ressource: The message to log
        db_pool: Database connection pool
    Returns:
        The ID of the inserted row
    """
    conn = db_pool.getconn()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO log_ressources_access (requested_ressource, fk_player) VALUES (%s, %s) RETURNING id",
        (requested_ressource, player_id)
    )
    row_id = cursor.fetchone()[0]
    conn.commit()
    cursor.close()
    db_pool.putconn(conn)
    return row_id
