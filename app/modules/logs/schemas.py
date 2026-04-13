from pydantic import BaseModel


class ResourceLogRequest(BaseModel):
    id_player: int
    requested_ressource: str
