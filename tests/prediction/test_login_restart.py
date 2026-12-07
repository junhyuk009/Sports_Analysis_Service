import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch


class LoginRestartTest(TestCase):
    def setUp(self):
        fake_st = MagicMock()
        fake_st.cache_resource.side_effect = lambda fn: fn
        path = Path(__file__).resolve().parents[2] / 'src/frontend/common/session.py'
        spec = importlib.util.spec_from_file_location('login_session_under_test', path)
        self.session = importlib.util.module_from_spec(spec)
        with patch.dict('sys.modules', {'streamlit': fake_st}):
            spec.loader.exec_module(self.session)
        self.state = type('State', (dict,), {
            '__getattr__': dict.__getitem__, '__setattr__': dict.__setitem__
        })()
        self.session.st.session_state = self.state

    def test_cookie_from_previous_run_is_rejected(self):
        self.session.st.context = SimpleNamespace(cookies={'football_login': 'old:ticket'})
        with patch.object(self.session, 'login_server_instance', return_value='new'):
            self.assertFalse(self.session.restore_login())
        self.session.st.html.assert_called_once()
        self.assertNotIn('login_user', self.state)

    def test_legacy_cookie_is_rejected(self):
        self.session.st.context = SimpleNamespace(cookies={'football_login': 'legacy-ticket'})
        self.assertFalse(self.session.restore_login())
        self.session.st.html.assert_called_once()

    def test_previous_run_clears_guest_and_user_state(self):
        self.state.update(_ui_server_instance='old', guest=True, login_user={'user_id': 'old'})
        with patch.object(self.session, 'login_server_instance', return_value='new'):
            self.session.reset_previous_server_session()
        self.assertNotIn('guest', self.state)
        self.assertNotIn('login_user', self.state)
        self.assertTrue(self.state['_explicit_logout'])

    def test_refresh_in_same_run_restores_login(self):
        self.session.st.context = SimpleNamespace(cookies={'football_login': 'current:ticket'})
        with patch.object(self.session, 'login_server_instance', return_value='current'), \
             patch('src.backend.core.vote_token.identify', return_value='user-id'), \
             patch('src.backend.database.db._get_database_url', return_value='mock-db'), \
             patch('psycopg.connect') as connect:
            connect.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = (
                'user-id', 'username', 'nickname', 'team-id'
            )
            self.assertTrue(self.session.restore_login())
        self.assertEqual(self.state.login_user['user_id'], 'user-id')
