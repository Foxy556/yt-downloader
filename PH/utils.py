import sqlite3
import json
from pathlib import Path
from datetime import datetime


class Database:
    def __init__(self, db_path=None):
        if db_path is None:
            self.db_path = Path.home() / "PHVD" / "history.db"
        else:
            self.db_path = Path(db_path)
        self.db_path.parent.mkdir(exist_ok=True)
        self.init_db()
    
    def init_db(self):
        """Inicializa o banco de dados"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                url TEXT NOT NULL,
                video_path TEXT,
                thumbnail_path TEXT,
                download_date TEXT,
                duration INTEGER,
                uploader TEXT
            )
        ''')
        conn.commit()
        conn.close()
    
    def add_to_history(self, title, url, video_path, thumbnail_path, duration=0, uploader=""):
        """Adiciona um registro ao histórico"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO history (title, url, video_path, thumbnail_path, download_date, duration, uploader)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (title, url, video_path, thumbnail_path, datetime.now().isoformat(), duration, uploader))
        conn.commit()
        conn.close()
    
    def get_history(self):
        """Retorna todo o histórico"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM history ORDER BY download_date DESC')
        rows = cursor.fetchall()
        conn.close()
        
        history = []
        for row in rows:
            history.append({
                'id': row[0],
                'title': row[1],
                'url': row[2],
                'video_path': row[3],
                'thumbnail_path': row[4],
                'download_date': row[5],
                'duration': row[6],
                'uploader': row[7]
            })
        return history
    
    def delete_from_history(self, history_id):
        """Remove um registro do histórico"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('DELETE FROM history WHERE id = ?', (history_id,))
        conn.commit()
        conn.close()


class Settings:
    def __init__(self, settings_path=None):
        if settings_path is None:
            self.settings_path = Path.home() / "PHVD" / "settings.json"
        else:
            self.settings_path = Path(settings_path)
        self.settings_path.parent.mkdir(exist_ok=True)
        self.default_settings = {
            'theme': 'default',
            'sound_enabled': True,
            'volume': 0.5
        }
        self.load_settings()
    
    def load_settings(self):
        """Carrega as configurações"""
        if self.settings_path.exists():
            try:
                with open(self.settings_path, 'r', encoding='utf-8') as f:
                    self.settings = json.load(f)
            except:
                self.settings = self.default_settings.copy()
        else:
            self.settings = self.default_settings.copy()
            self.save_settings()
    
    def save_settings(self):
        """Salva as configurações"""
        with open(self.settings_path, 'w', encoding='utf-8') as f:
            json.dump(self.settings, f, indent=4, ensure_ascii=False)
    
    def get(self, key):
        """Retorna o valor de uma configuração"""
        return self.settings.get(key, self.default_settings.get(key))
    
    def set(self, key, value):
        """Define o valor de uma configuração"""
        self.settings[key] = value
        self.save_settings()


# Estilos do aplicativo
THEMES = {
    'default': {
        'name': 'Clássico',
        'primary': '#FF9900',  # Laranja
        'secondary': '#000000',  # Preto
        'background': '#1A1A1A',
        'surface': '#2A2A2A',
        'text': '#FFFFFF',
        'text_secondary': '#CCCCCC'
    },
    'dark_orange': {
        'name': 'Laranja Escuro',
        'primary': '#FF6600',
        'secondary': '#0A0A0A',
        'background': '#0F0F0F',
        'surface': '#1F1F1F',
        'text': '#FFFFFF',
        'text_secondary': '#AAAAAA'
    },
    'neon': {
        'name': 'Néon',
        'primary': '#FF0080',
        'secondary': '#000000',
        'background': '#0A0A0A',
        'surface': '#1A1A1A',
        'text': '#FFFFFF',
        'text_secondary': '#FF0080'
    },
    'minimal': {
        'name': 'Minimalista',
        'primary': '#FFAA00',
        'secondary': '#1A1A1A',
        'background': '#2A2A2A',
        'surface': '#3A3A3A',
        'text': '#FFFFFF',
        'text_secondary': '#BBBBBB'
    },
    'vibrant': {
        'name': 'Vibrante',
        'primary': '#FF5500',
        'secondary': '#000000',
        'background': '#151515',
        'surface': '#252525',
        'text': '#FFFFFF',
        'text_secondary': '#FFAA00'
    }
}
