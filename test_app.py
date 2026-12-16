import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from app import app, db


class GymTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        original = app.config.copy()
        self.addCleanup(app.config.update, original)
        app.config.update(TESTING=True, DATABASE=Path(tmp.name)/'test.db', seeded=None)
        self.client = app.test_client()
        self.client.get('/')
        self.post('/register', name='alex', password='sample123')

    def post(self, path, **data):
        with self.client.session_transaction() as s:
            data['token'] = s['token']
        return self.client.post(path, data=data, follow_redirects=True).get_data(as_text=True)

    def mine(self):
        return self.client.get('/mine').get_data(as_text=True)

    def test_booking(self):
        self.assertIn('Вы записаны!', self.post('/book/5'))
        self.assertIn('Йога', self.mine())
        self.assertIn('Свободно 11 из 12', self.mine())

    def test_cancel(self):
        self.post('/book/5')
        self.post('/cancel/5')
        self.assertNotIn('Йога', self.mine())

    def test_duplicate(self):
        self.post('/book/5')
        self.assertIn('уже записаны', self.post('/book/5'))
        self.assertIn('11 из 12', self.mine())

    def test_last_seat(self):
        with app.app_context(), db() as con:
            con.execute('UPDATE lessons SET capacity=1 WHERE id=5')
        self.post('/book/5')
        self.post('/logout')
        self.post('/register', name='maria', password='sample456')
        self.assertIn('Свободных мест нет', self.post('/book/5'))
        self.assertIn('Запись не найдена', self.post('/cancel/5'))
        self.assertNotIn('Йога', self.mine())

    def test_guest(self):
        self.post('/logout')
        self.assertIn('Вход', self.post('/book/5'))

    def test_login(self):
        self.post('/book/5')
        self.post('/logout')
        self.assertIn('Проверьте', self.post('/login', name='alex', password='invalid'))
        self.post('/login', name='alex', password='sample123')
        self.assertIn('Йога', self.mine())

    def test_csrf(self):
        self.assertEqual(self.client.post('/book/5').status_code, 400)

    def test_past(self):
        with app.app_context(), db() as con:
            con.execute("UPDATE lessons SET start='2000-01-01 09:00' WHERE id=5")
        self.assertIn('уже началось', self.post('/book/5'))

    def test_team(self):
        page = self.client.get('/team').get_data(as_text=True)
        self.assertIn('Елена Мирова', page)
        self.assertIn('Анна Белова', page)

    def test_favorite(self):
        import json
        self.assertEqual(json.loads(self.post('/favorite/5'))['saved'], ['Йога'])
        self.assertEqual(json.loads(self.post('/favorite/9'))['saved'], [])
