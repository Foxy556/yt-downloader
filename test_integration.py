import unittest
import os
import shutil
import sqlite3
import json
from pathlib import Path
from main import Database, Settings, download_thumbnail, _is_probably_url

class TestIntegration(unittest.TestCase):
    def setUp(self):
        # Criar diretório temporário para testes
        self.test_dir = Path("test_env")
        self.test_dir.mkdir(exist_ok=True)
        self.db_path = self.test_dir / "test_history.db"
        self.settings_path = self.test_dir / "test_settings.json"
        
        self.db = Database(self.db_path)
        self.settings = Settings(self.settings_path)

    def tearDown(self):
        # Limpar diretório temporário
        if self.test_dir.exists():
            shutil.rmtree(self.test_dir)

    def test_database_init(self):
        self.assertTrue(self.db_path.exists())
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='history'")
        self.assertIsNotNone(cursor.fetchone())
        conn.close()

    def test_database_add_get_delete(self):
        self.db.add_to_history(
            title="Test Video",
            url="https://www.youtube.com/watch?v=123",
            video_path="downloads/test.mp4",
            thumbnail_path="downloads/thumbnails/test.jpg",
            duration=120,
            uploader="Test Uploader"
        )
        
        history = self.db.get_history()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]['title'], "Test Video")
        self.assertEqual(history[0]['uploader'], "Test Uploader")
        
        history_id = history[0]['id']
        self.db.delete_from_history(history_id)
        
        history_after = self.db.get_history()
        self.assertEqual(len(history_after), 0)

    def test_settings_load_save(self):
        self.settings.set('theme', 'dark')
        self.assertEqual(self.settings.get('theme'), 'dark')
        
        # Recarregar para verificar persistência
        new_settings = Settings(self.settings_path)
        self.assertEqual(new_settings.get('theme'), 'dark')

    def test_url_validation(self):
        self.assertTrue(_is_probably_url("https://youtube.com"))
        self.assertTrue(_is_probably_url("http://google.com"))
        self.assertFalse(_is_probably_url("not a url"))
        self.assertFalse(_is_probably_url(""))

    def test_download_thumbnail_invalid_url(self):
        # Testar com URL inválida (não deve quebrar)
        result = download_thumbnail(None, "Test", self.test_dir)
        self.assertIsNone(result)
        
        result = download_thumbnail("", "Test", self.test_dir)
        self.assertIsNone(result)

if __name__ == "__main__":
    unittest.main()
