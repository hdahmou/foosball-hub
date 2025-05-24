import base64
from typing import Dict, List

import bcrypt
import psycopg2
import psycopg2.extras
from Cryptodome.Cipher import AES
from Cryptodome.Util import Padding
from psycopg2.pool import SimpleConnectionPool


class PlayerHistory:
    def __init__(self, db_pool: SimpleConnectionPool):
        self.conn = db_pool.getconn()
        self.db_pool = db_pool
        self.conn.autocommit = False


    def close_connection(self):
        """
        Close the database connection.
        """
        self.db_pool.putconn(self.conn)


    def _get_cursor(self):
        return self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)


    def get_players(self) -> List[Dict]:
        cursor = self._get_cursor()
        query = "SELECT id, username FROM player WHERE is_active = true ORDER BY username ASC" 
        cursor.execute(query)
        players = cursor.fetchall()
        cursor.close()
        return players


    def get_players_elo(self) -> List[Dict]:
        # for each player get the last elo score per time
        cursor = self._get_cursor()
        query = """
            WITH latest_games AS (
                SELECT 
                    pg.fk_player,
                    pg.elo_score,
                    g.start_time,
                    ROW_NUMBER() OVER (PARTITION BY pg.fk_player ORDER BY g.start_time DESC) as rn
                FROM player_game pg
                JOIN game g ON pg.fk_game = g.id
            )
            SELECT 
                p.id as player_id,
                p.username,
                COALESCE(lg.elo_score, 1000) as elo_score
            FROM player p
            LEFT JOIN latest_games lg ON p.id = lg.fk_player AND lg.rn = 1
            WHERE p.is_active = true and p.is_competitive = true
            ORDER BY elo_score DESC, p.username ASC
        """
        cursor.execute(query)
        elo_per_player = []
        for row in cursor.fetchall():
            elo_per_player.append({
                'player_id': row["player_id"],
                'username': row['username'], 
                'elo_score': row['elo_score']
            })
        cursor.close()
        return elo_per_player
    

    def add_player(self, username, is_competitive, password):
        cursor = self._get_cursor()
        try:    
            # Check if username already exists
            cursor.execute("SELECT id FROM player WHERE LOWER(username) = LOWER(%s)", (username,))
            if cursor.fetchone():
                return {"error": "Username already exists"}
            
            # Hash password using bcrypt
            password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            
            # Insert new player
            cursor.execute(
                "INSERT INTO player (username, is_competitive, is_active, password_hash) VALUES (%s, %s, %s, %s) RETURNING id", 
                (username, is_competitive, True, password_hash)
            )
            player_id = cursor.fetchone()["id"]
            
            self.conn.commit()
            response = {"message": "Player added successfully", "id": player_id}
        except Exception as e:
            self.conn.rollback()
            response = {"error": f"Failed to add player: {str(e)}"}
        finally:
            cursor.close()
        return response


    def check_user_password(self, username, password):
        cursor = self._get_cursor()
        cursor.execute("SELECT id, password_hash FROM player WHERE LOWER(username) = %s AND is_active = True", (username.lower(),))
        result = cursor.fetchone()
        
        if result:
            if bcrypt.checkpw(password.encode('utf-8'), result["password_hash"].encode('utf-8')):
                cursor.execute("SELECT id, username, is_competitive FROM player WHERE id = %s", (result["id"],))
                result = cursor.fetchone()
                response = {"id": result["id"], "username": result["username"], "is_competitive": result["is_competitive"]}
            else:
                response = {"error": "Incorrect password"}
        else:
            response = {"error": "User not found"}
        cursor.close()
        return response


    def update_password(self, id, current_password, new_password):
        cursor = self._get_cursor()
        cursor.execute("SELECT password_hash FROM player WHERE id = %s", (id,))
        result = cursor.fetchone()

        if result:
            if bcrypt.checkpw(current_password.encode('utf-8'), result["password_hash"].encode('utf-8')):
                new_password_hash = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
                cursor.execute("UPDATE player SET password_hash = %s WHERE id = %s", (new_password_hash, id))
                self.conn.commit()
                response = {"message": "Password updated successfully"}
            else:
                response = {"error": "Incorrect current password"}
        else:
            response = {"error": "User not found"}
        cursor.close()
        return response
    

    def reset_password(self, player_id, secret_key):
        cursor = self._get_cursor()
        cursor.execute("SELECT username FROM player WHERE id = %s", (player_id,))
        result = cursor.fetchone()
        if result:
            block_size = 16
            cipher = AES.new(secret_key.encode('ascii'), AES.MODE_ECB)
            temp = "ID:" + str(player_id) + ";Name:" + result["username"] + ";"
            password = cipher.encrypt(Padding.pad(temp.encode('utf-8'), block_size, style='pkcs7'))
            new_password = base64.b64encode(password, altchars='-_'.encode())
            new_password_hash = bcrypt.hashpw(new_password, bcrypt.gensalt()).decode('utf-8')
            cursor.execute("UPDATE player SET password_hash = %s WHERE id = %s", (new_password_hash, player_id))
            self.conn.commit()
            response = {"message": "Password reset successfully for user: " + result["username"] + " with id: " + str(player_id)}
        else:
            response = {"error": "User not found"}
        cursor.close()
        return response


    def update_competitive_status(self, id, is_competitive):
        cursor = self._get_cursor()
        try:
            # Update player's competitive status
            cursor.execute("UPDATE player SET is_competitive = %s WHERE id = %s", (is_competitive, id))
            
            # Log the change in competitive_flag_switch table
            cursor.execute(
                "INSERT INTO competitive_flag_switch (fk_player, new_state) VALUES (%s, %s)",
                (id, is_competitive)
            )
            
            self.conn.commit()
            response = {"message": "Competitive status updated successfully"}
        except Exception as e:
            self.conn.rollback()
            response = {"error": f"Failed to update competitive status: {str(e)}"}
        finally:
            cursor.close()
        return response