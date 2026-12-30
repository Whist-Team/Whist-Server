import unittest
from datetime import timedelta
from unittest.mock import MagicMock

from starlette.testclient import TestClient

from whist_server import app
from whist_server.services.authentication import create_access_token
from whist_server.services.channel_service import ChannelService
from whist_server.services.error import UserNotFoundError
from whist_server.services.room_db_service import RoomDatabaseService
from whist_server.services.user_db_service import UserDatabaseService


class EntryAuthenticationTestCase(unittest.TestCase):
    """Covers the credentials check of the room websocket entry."""

    def setUp(self) -> None:
        self.player = MagicMock(username='marcel')
        self.user_service = MagicMock()
        self.user_service.get_by_username = MagicMock(return_value=self.player)
        self.room = MagicMock()
        self.room.has_joined = MagicMock(return_value=True)
        self.room_service = MagicMock()
        self.room_service.get = MagicMock(return_value=self.room)
        self.channel_service = MagicMock()
        app.dependency_overrides[UserDatabaseService] = lambda: self.user_service
        app.dependency_overrides[RoomDatabaseService] = lambda: self.room_service
        app.dependency_overrides[ChannelService] = lambda: self.channel_service
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.pop(UserDatabaseService, None)
        app.dependency_overrides.pop(RoomDatabaseService, None)
        app.dependency_overrides.pop(ChannelService, None)

    def _receive_close(self, token: str) -> dict:
        with self.client.websocket_connect('/room/test') as websocket:
            websocket.send_text(token)
            return websocket.receive()

    def _assert_rejected(self, response: dict) -> None:
        self.assertEqual('websocket.close', response['type'])
        self.assertEqual('Invalid credentials', response['reason'])
        self.channel_service.attach.assert_not_called()

    def test_valid_token_gets_attached(self):
        token = create_access_token({'sub': 'marcel'})
        with self.client.websocket_connect('/room/test') as websocket:
            websocket.send_text(token)
            self.assertEqual('200', websocket.receive_text())
        self.channel_service.attach.assert_called_once()

    def test_malformed_token_is_rejected(self):
        response = self._receive_close('not-a-token')
        self._assert_rejected(response)

    def test_empty_token_is_rejected(self):
        response = self._receive_close('')
        self._assert_rejected(response)

    def test_expired_token_is_rejected(self):
        token = create_access_token({'sub': 'marcel'}, expires_delta=timedelta(seconds=-1))
        response = self._receive_close(token)
        self._assert_rejected(response)

    def test_token_without_username_is_rejected(self):
        token = create_access_token({'name': 'marcel'})
        response = self._receive_close(token)
        self._assert_rejected(response)

    def test_token_of_unknown_user_is_rejected(self):
        self.user_service.get_by_username = MagicMock(side_effect=UserNotFoundError('ghost'))
        token = create_access_token({'sub': 'ghost'})
        response = self._receive_close(token)
        self._assert_rejected(response)

    def test_disconnect_without_token_does_not_attach(self):
        with self.client.websocket_connect('/room/test') as websocket:
            websocket.close()
        self.channel_service.attach.assert_not_called()
