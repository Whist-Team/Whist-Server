"""Routes of the websocket communication."""
from typing import Optional

from fastapi import APIRouter, Depends, WebSocket
from jwt.exceptions import InvalidTokenError
from starlette.websockets import WebSocketDisconnect
from whist_core.error.table_error import PlayerNotJoinedError
from whist_core.user.player import Player

from whist_server.services.authentication import get_current_user
from whist_server.services.channel_service import ChannelService
from whist_server.services.error import CredentialsException, RoomNotFoundError, UserNotFoundError
from whist_server.services.room_db_service import RoomDatabaseService
from whist_server.services.user_db_service import UserDatabaseService
from whist_server.web_socket.subscriber import Subscriber

router = APIRouter()


async def _authenticate(websocket: WebSocket,
                        user_service: UserDatabaseService) -> Optional[Player]:
    """
    Reads the token from the client and resolves the player it was issued for.
    Closes the websocket with a reason if the client sends no valid credentials.
    :param websocket: communication end point of the client
    :param user_service: handles all request to the db regarding users
    :return: the authenticated player or None if authentication failed
    """
    try:
        token = await websocket.receive_text()
    except WebSocketDisconnect:
        return None
    try:
        return await get_current_user(token, user_service)
    except (InvalidTokenError, CredentialsException, UserNotFoundError):
        await websocket.close(reason='Invalid credentials')
        return None


@router.websocket('/ping')
async def ping(websocket: WebSocket):
    """
    Sends 'pong' to the client as response.
    :param websocket: communication end point of the client
    """
    await websocket.accept()
    await websocket.send_text('pong')


@router.websocket('/room/{room_id}')
async def subscribe_room(websocket: WebSocket, room_id: str,
                         channel_service: ChannelService = Depends(ChannelService),
                         room_service: RoomDatabaseService = Depends(RoomDatabaseService),
                         user_service: UserDatabaseService = Depends(UserDatabaseService)):
    """
    Clients requests to subscribe to room's side channel.
    :param websocket: communication end point of the client. The body of the request must contain
    the bare string token.
    :param room_id: ID of the room to which should be subscribed
    :param channel_service: handles the websocket management.
    :param room_service: handles all request to the db regarding rooms.
    :param user_service: handles all request to the db regarding users.
    :return: Sends response to the websockets. No return.
    """
    await websocket.accept()
    player = await _authenticate(websocket, user_service)
    if player is None:
        return
    try:
        subscriber = Subscriber(websocket)
        room = room_service.get(room_id)
        if not room.has_joined(player):
            raise PlayerNotJoinedError()
        channel_service.attach(room_id, subscriber)
        await websocket.send_text('200')
    except RoomNotFoundError:
        await websocket.close(reason='Room not found')
    except PlayerNotJoinedError:
        await websocket.close(reason='User not joined')
