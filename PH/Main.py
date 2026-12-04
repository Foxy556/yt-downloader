import sys
import os
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QPushButton, QLineEdit, QLabel, 
                             QScrollArea, QFrame, QStackedWidget, QComboBox,
                             QSlider, QMessageBox, QProgressBar)
from PyQt5.QtCore import Qt, QPropertyAnimation, QEasingCurve, QThread, pyqtSignal, QTimer, QRect
from PyQt5.QtGui import QPixmap, QFont, QPainter, QColor, QIcon
from PyQt5.QtMultimedia import QSound
from downloader import PHDownloader
from utils import Database, Settings, THEMES
from pathlib import Path
import requests
from io import BytesIO


class InfoThread(QThread):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    
    def __init__(self, downloader, url):
        super().__init__()
        self.downloader = downloader
        self.url = url
    
    def run(self):
        try:
            info = self.downloader.get_video_info(self.url)
            if info:
                # Carrega a miniatura na thread para não travar a UI
                if info.get('thumbnail'):
                    try:
                        response = requests.get(info['thumbnail'], timeout=10)
                        info['thumbnail_data'] = response.content
                    except:
                        info['thumbnail_data'] = None
                self.finished.emit(info)
            else:
                self.error.emit("Não foi possível carregar as informações do vídeo")
        except Exception as e:
            self.error.emit(str(e))


class DownloadThread(QThread):
    progress = pyqtSignal(dict)
    finished = pyqtSignal(str)
    error = pyqtSignal(str)
    
    def __init__(self, downloader, url):
        super().__init__()
        self.downloader = downloader
        self.url = url
    
    def run(self):
        try:
            def progress_hook(d):
                if d['status'] == 'downloading':
                    self.progress.emit(d)
            
            video_path = self.downloader.download_video(self.url, progress_hook)
            if video_path:
                self.finished.emit(video_path)
            else:
                self.error.emit("Erro ao baixar o vídeo")
        except Exception as e:
            self.error.emit(str(e))


class CustomTitleBar(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.parent = parent
        self.setFixedHeight(40)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.drag_position = None
        
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_position = event.globalPos() - self.parent.frameGeometry().topLeft()
            event.accept()
    
    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.LeftButton and self.drag_position:
            self.parent.move(event.globalPos() - self.drag_position)
            event.accept()
    
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(0, 0, 0))


class CustomButton(QPushButton):
    def __init__(self, text="", parent=None, color="#FF9900"):
        super().__init__(text, parent)
        self.color = color
        self.setFixedHeight(40)
        self.setCursor(Qt.PointingHandCursor)
        self.update_style()
    
    def update_style(self):
        self.setStyleSheet(f"""
            QPushButton {{
                background-color: {self.color};
                color: white;
                border: none;
                border-radius: 8px;
                font-size: 14px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {self.lighten_color(self.color)};
            }}
            QPushButton:pressed {{
                background-color: {self.darken_color(self.color)};
            }}
        """)
    
    def lighten_color(self, color):
        # Clareamento simplificado da cor
        color_map = {
            "#FF9900": "#FFAA33",
            "#FF6600": "#FF7700",
            "#FF0080": "#FF3399",
            "#FFAA00": "#FFBB33",
            "#FF5500": "#FF6600"
        }
        return color_map.get(color, color)
    
    def darken_color(self, color):
        # Escurecimento simplificado da cor
        color_map = {
            "#FF9900": "#CC7700",
            "#FF6600": "#CC4400",
            "#FF0080": "#CC0066",
            "#FFAA00": "#CC8800",
            "#FF5500": "#CC3300"
        }
        return color_map.get(color, color)


class TitleButton(QPushButton):
    def __init__(self, icon_text, parent=None):
        super().__init__(icon_text, parent)
        self.setFixedSize(30, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("""
            QPushButton {
                background-color: #333333;
                color: white;
                border: none;
                border-radius: 15px;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #444444;
            }
            QPushButton:pressed {
                background-color: #222222;
            }
        """)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = Settings()
        self.db = Database()
        self.downloader = PHDownloader()
        self.current_theme = THEMES[self.settings.get('theme')]
        self.download_thread = None
        self.info_thread = None
        
        self.init_ui()
        self.load_theme()
        
    def init_ui(self):
        self.setWindowFlags(Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setGeometry(100, 100, 1200, 700)
        
        # Container principal
        main_widget = QWidget()
        main_widget.setObjectName("mainWidget")
        self.setCentralWidget(main_widget)
        
        layout = QVBoxLayout(main_widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # Barra de título
        title_bar = CustomTitleBar(self)
        title_layout = QHBoxLayout(title_bar)
        title_layout.setContentsMargins(15, 5, 15, 5)
        
        title_label = QLabel("🎥 PHVD")
        title_label.setStyleSheet("""
            color: #FFFFFF;
            font-size: 22px;
            font-weight: 700;
            font-family: 'Segoe UI', Arial, sans-serif;
            text-shadow: 0 0 10px rgba(255,165,0,0.8),
                        0 0 20px rgba(255,165,0,0.6),
                        0 0 30px rgba(255,165,0,0.4);
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 rgba(255,165,0,0.1),
                stop:1 rgba(255,165,0,0.05));
            padding: 8px 15px;
            border-radius: 12px;
            border: 1px solid rgba(255,165,0,0.3);
        """)
        title_layout.addWidget(title_label)
        title_layout.addStretch()
        
        # Botões de controle da janela
        self.minimize_btn = TitleButton("−")
        self.minimize_btn.clicked.connect(self.showMinimized)
        self.maximize_btn = TitleButton("□")
        self.maximize_btn.clicked.connect(self.toggle_maximize)
        self.close_btn = TitleButton("×")
        self.close_btn.clicked.connect(self.close)
        self.close_btn.setStyleSheet(self.close_btn.styleSheet().replace("#333333", "#CC0000").replace("#444444", "#FF0000"))
        
        title_layout.addWidget(self.minimize_btn)
        title_layout.addWidget(self.maximize_btn)
        title_layout.addWidget(self.close_btn)
        
        layout.addWidget(title_bar)
        
        # Conteúdo principal
        content_layout = QHBoxLayout()
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        
        # Menu lateral
        self.sidebar = QFrame()
        self.sidebar.setFixedWidth(200)
        self.sidebar.setObjectName("sidebar")
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(10, 20, 10, 20)
        sidebar_layout.setSpacing(10)
        
        # Botões do menu
        self.menu_buttons = []
        self.home_btn = CustomButton("🏠 Início", self, self.current_theme['primary'])
        self.home_btn.clicked.connect(lambda: self.switch_page(0))
        self.menu_buttons.append(self.home_btn)

        self.history_btn = CustomButton("📚 Histórico", self, self.current_theme['primary'])
        self.history_btn.clicked.connect(lambda: self.switch_page(1))
        self.menu_buttons.append(self.history_btn)

        self.settings_btn = CustomButton("🎨 Configurações", self, self.current_theme['primary'])
        self.settings_btn.clicked.connect(lambda: self.switch_page(2))
        self.menu_buttons.append(self.settings_btn)
        
        # Destaca o primeiro botão
        self.update_menu_selection(0)
        
        sidebar_layout.addWidget(self.home_btn)
        sidebar_layout.addWidget(self.history_btn)
        sidebar_layout.addWidget(self.settings_btn)
        sidebar_layout.addStretch()
        
        content_layout.addWidget(self.sidebar)
        
        # Área de conteúdo
        self.stacked_widget = QStackedWidget()
        self.stacked_widget.setObjectName("contentArea")
        
        # Página Início
        self.home_page = self.create_home_page()
        self.home_page.setWindowOpacity(1.0)
        self.stacked_widget.addWidget(self.home_page)
        
        # Página Histórico
        self.history_page = self.create_history_page()
        self.history_page.setWindowOpacity(1.0)
        self.stacked_widget.addWidget(self.history_page)
        
        # Página Configurações
        self.settings_page = self.create_settings_page()
        self.settings_page.setWindowOpacity(1.0)
        self.stacked_widget.addWidget(self.settings_page)
        
        content_layout.addWidget(self.stacked_widget, 1)
        
        layout.addLayout(content_layout)
        
        self.setStyleSheet(self.get_main_style())
        
    def create_home_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(20)
        
        # Título
        title = QLabel("Baixar Vídeo")
        title.setStyleSheet("""
            font-size: 36px;
            font-weight: 800;
            color: #FFFFFF;
            text-shadow: 3px 3px 6px rgba(0,0,0,0.9),
                        0 0 25px rgba(255,165,0,0.7),
                        0 0 50px rgba(255,165,0,0.4),
                        0 0 75px rgba(255,165,0,0.2);
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 rgba(255,165,0,0.15),
                stop:0.3 rgba(255,165,0,0.25),
                stop:0.7 rgba(255,100,0,0.2),
                stop:1 rgba(255,165,0,0.1));
            padding: 20px 30px;
            border-radius: 20px;
            margin-bottom: 25px;
            border: 2px solid rgba(255,165,0,0.3);
            box-shadow: 0 8px 25px rgba(255,165,0,0.3),
                       inset 0 1px 0 rgba(255,255,255,0.1);
            letter-spacing: 1px;
        """)
        layout.addWidget(title)
        
        # Campo de entrada de URL
        url_layout = QHBoxLayout()
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Cole o link do vídeo aqui...")
        self.url_input.setStyleSheet("""
            QLineEdit {
                padding: 18px 25px;
                border: 2px solid qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(255,165,0,0.4),
                    stop:1 rgba(255,100,0,0.4));
                border-radius: 18px;
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(35,35,35,0.95),
                    stop:1 rgba(25,25,25,0.9));
                color: #FFFFFF;
                font-size: 15px;
                font-family: 'Segoe UI', Arial, sans-serif;
                font-weight: 400;
                selection-background-color: rgba(255,165,0,0.5);
                box-shadow: inset 0 3px 6px rgba(0,0,0,0.4),
                           0 2px 8px rgba(0,0,0,0.2);
                transition: all 0.3s ease;
            }
            QLineEdit:focus {
                border-color: rgba(255,165,0,0.9);
                box-shadow: 0 0 25px rgba(255,165,0,0.4),
                           0 5px 15px rgba(0,0,0,0.3),
                           inset 0 3px 6px rgba(0,0,0,0.4);
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(45,45,45,0.98),
                    stop:1 rgba(35,35,35,0.95));
            }
            QLineEdit::placeholder {
                color: rgba(255,255,255,0.5);
                font-style: italic;
                font-weight: 300;
            }
            QLineEdit:hover {
                border-color: rgba(255,165,0,0.7);
                box-shadow: 0 0 18px rgba(255,165,0,0.2),
                           inset 0 3px 6px rgba(0,0,0,0.4);
            }
        """)
        url_layout.addWidget(self.url_input)
        
        load_btn = CustomButton("🔍 BUSCAR INFORMAÇÕES", self, self.current_theme['primary'])
        load_btn.clicked.connect(self.load_video_info)
        url_layout.addWidget(load_btn)
        
        layout.addLayout(url_layout)
        

        # Область превью

        self.preview_frame = QFrame()

        self.preview_frame.setStyleSheet("""

            QFrame {

                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,

                    stop:0 rgba(35,35,35,0.98),

                    stop:0.5 rgba(28,28,28,0.96),

                    stop:1 rgba(20,20,20,0.94));

                border-radius: 25px;

                border: 3px solid qlineargradient(x1:0, y1:0, x2:1, y2:0,

                    stop:0 rgba(255,165,0,0.6),

                    stop:1 rgba(255,100,0,0.6));

                box-shadow: 0 12px 35px rgba(0,0,0,0.6),

                           0 0 40px rgba(255,165,0,0.15),

                           inset 0 2px 0 rgba(255,255,255,0.08),

                           inset 0 -2px 0 rgba(0,0,0,0.1);

                backdrop-filter: blur(8px);

                transition: all 0.4s ease;

            }

        """)

        self.preview_frame.hide()

        preview_layout = QVBoxLayout(self.preview_frame)

        preview_layout.setContentsMargins(20, 20, 20, 20)

        preview_layout.setSpacing(15)

        

        self.thumbnail_label = QLabel()

        self.thumbnail_label.setAlignment(Qt.AlignCenter)

        self.thumbnail_label.setStyleSheet("""
            border-radius: 15px;
            background: rgba(30,30,30,0.8);
            border: 2px solid rgba(255,165,0,0.3);
            box-shadow: inset 0 2px 4px rgba(0,0,0,0.3);
            transition: all 0.4s ease;
            min-height: 250px;
            max-height: 350px;
        """)

        self.thumbnail_label.setScaledContents(True)

        self.thumbnail_label.setMaximumHeight(350)

        preview_layout.addWidget(self.thumbnail_label)

        

        self.video_title = QLabel()

        self.video_title.setStyleSheet("""
            font-size: 24px;
            font-weight: 700;
            color: #FFFFFF;
            text-shadow: 2px 2px 4px rgba(0,0,0,0.9),
                        0 0 15px rgba(255,165,0,0.3);
            margin-top: 15px;
            margin-bottom: 8px;
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 rgba(255,165,0,0.08),
                stop:0.5 rgba(255,165,0,0.12),
                stop:1 rgba(255,165,0,0.08));
            padding: 15px 20px;
            border-radius: 15px;
            border: 1px solid rgba(255,165,0,0.2);
            box-shadow: inset 0 1px 0 rgba(255,255,255,0.1),
                       0 2px 8px rgba(255,165,0,0.1);
            letter-spacing: 0.5px;
        """)

        self.video_title.setWordWrap(True)

        preview_layout.addWidget(self.video_title)

        

        self.video_info = QLabel()

        self.video_info.setStyleSheet("""
            font-size: 15px;
            font-weight: 400;
            color: rgba(220,220,220,0.95);
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 rgba(255,165,0,0.08),
                stop:1 rgba(255,165,0,0.05));
            padding: 12px 18px;
            border-radius: 12px;
            margin-bottom: 20px;
            border-left: 4px solid rgba(255,165,0,0.5);
            box-shadow: inset 0 1px 0 rgba(255,255,255,0.05),
                       0 2px 6px rgba(0,0,0,0.2);
            line-height: 1.4;
            text-shadow: 0 1px 1px rgba(0,0,0,0.5);
        """)

        preview_layout.addWidget(self.video_info)

        

        # Botões de ação

        buttons_layout = QHBoxLayout()

        buttons_layout.setSpacing(15)

        

        self.download_btn = CustomButton("🚀 BAIXAR VÍDEO", self, self.current_theme['primary'])
        self.download_btn.clicked.connect(self.start_download)
        buttons_layout.addWidget(self.download_btn)
        
        self.folder_btn = CustomButton("📁 ABRIR PASTA", self, "#444444")
        self.folder_btn.clicked.connect(self.open_download_folder)
        buttons_layout.addWidget(self.folder_btn)

        

        preview_layout.addLayout(buttons_layout)

        

        # Barra de progresso

        self.progress_bar = QProgressBar()

        self.progress_bar.setStyleSheet("""
            QProgressBar {
                border: 3px solid qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(255,165,0,0.6),
                    stop:1 rgba(255,100,0,0.6));
                border-radius: 15px;
                text-align: center;
                color: #FFFFFF;
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(30,30,30,0.9),
                    stop:1 rgba(20,20,20,0.8));
                padding: 3px;
                font-weight: 600;
                font-size: 13px;
                font-family: 'Segoe UI', Arial, sans-serif;
                box-shadow: inset 0 3px 6px rgba(0,0,0,0.6),
                           0 2px 8px rgba(0,0,0,0.3);
                text-shadow: 0 1px 2px rgba(0,0,0,0.8);
                letter-spacing: 0.5px;
            }
            QProgressBar::chunk {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(255,165,0,0.9),
                    stop:0.3 rgba(255,200,0,0.9),
                    stop:0.7 rgba(255,140,0,0.9),
                    stop:1 rgba(255,100,0,0.9));
                border-radius: 12px;
                box-shadow: 0 0 15px rgba(255,165,0,0.6),
                           inset 0 1px 0 rgba(255,255,255,0.2),
                           inset 0 -1px 0 rgba(0,0,0,0.2);
                border: 1px solid rgba(255,255,255,0.3);
                animation: pulse 2s ease-in-out infinite alternate;
            }
        """)

        self.progress_bar.hide()

        preview_layout.addWidget(self.progress_bar)

        

        layout.addWidget(self.preview_frame)

        layout.addStretch()

        

        return page

    

    def create_history_page(self):

        page = QWidget()

        layout = QVBoxLayout(page)

        layout.setContentsMargins(40, 40, 40, 40)

        layout.setSpacing(20)

        

        title = QLabel("Histórico de Downloads")

        title.setStyleSheet("""
            font-size: 36px;
            font-weight: 800;
            color: #FFFFFF;
            text-shadow: 3px 3px 6px rgba(0,0,0,0.9),
                        0 0 25px rgba(255,165,0,0.7),
                        0 0 50px rgba(255,165,0,0.4),
                        0 0 75px rgba(255,165,0,0.2);
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 rgba(255,165,0,0.15),
                stop:0.3 rgba(255,165,0,0.25),
                stop:0.7 rgba(255,100,0,0.2),
                stop:1 rgba(255,165,0,0.1));
            padding: 20px 30px;
            border-radius: 20px;
            margin-bottom: 25px;
            border: 2px solid rgba(255,165,0,0.3);
            box-shadow: 0 8px 25px rgba(255,165,0,0.3),
                       inset 0 1px 0 rgba(255,255,255,0.1);
            letter-spacing: 1px;
        """)

        layout.addWidget(title)

        

        scroll = QScrollArea()

        scroll.setWidgetResizable(True)

        scroll.setStyleSheet("""

            QScrollArea {

                border: none;

                background-color: transparent;

            }

        """)

        

        self.history_widget = QWidget()

        self.history_layout = QVBoxLayout(self.history_widget)

        self.history_layout.setSpacing(15)

        

        scroll.setWidget(self.history_widget)

        layout.addWidget(scroll)

        

        self.load_history()

        

        return page

    

    def create_settings_page(self):

        page = QWidget()

        layout = QVBoxLayout(page)

        layout.setContentsMargins(40, 40, 40, 40)

        layout.setSpacing(20)

        

        title = QLabel("Configurações")

        title.setStyleSheet("""
            font-size: 36px;
            font-weight: 800;
            color: #FFFFFF;
            text-shadow: 3px 3px 6px rgba(0,0,0,0.9),
                        0 0 25px rgba(255,165,0,0.7),
                        0 0 50px rgba(255,165,0,0.4),
                        0 0 75px rgba(255,165,0,0.2);
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 rgba(255,165,0,0.15),
                stop:0.3 rgba(255,165,0,0.25),
                stop:0.7 rgba(255,100,0,0.2),
                stop:1 rgba(255,165,0,0.1));
            padding: 20px 30px;
            border-radius: 20px;
            margin-bottom: 25px;
            border: 2px solid rgba(255,165,0,0.3);
            box-shadow: 0 8px 25px rgba(255,165,0,0.3),
                       inset 0 1px 0 rgba(255,255,255,0.1);
            letter-spacing: 1px;
        """)

        layout.addWidget(title)

        

        # Seleção de tema

        theme_label = QLabel("Estilo do aplicativo:")

        theme_label.setStyleSheet("font-size: 16px; color: white;")

        layout.addWidget(theme_label)

        

        self.theme_combo = QComboBox()

        for key, theme in THEMES.items():

            self.theme_combo.addItem(theme['name'], key)

        self.theme_combo.setCurrentText(THEMES[self.settings.get('theme')]['name'])

        self.theme_combo.currentIndexChanged.connect(self.change_theme)

        self.theme_combo.setStyleSheet("""

            QComboBox {

                padding: 12px 15px;

                border: 2px solid rgba(255,165,0,0.5);

                border-radius: 12px;

                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,

                    stop:0 rgba(35,35,35,0.9),

                    stop:1 rgba(25,25,25,0.8));

                color: #FFFFFF;

                font-size: 14px;

                font-family: 'Segoe UI', Arial, sans-serif;

                font-weight: 500;

                box-shadow: inset 0 2px 4px rgba(0,0,0,0.3),

                           0 2px 8px rgba(0,0,0,0.2);

                transition: all 0.3s ease;

            }

            QComboBox::drop-down {

                border: none;

            }

            QComboBox QAbstractItemView {

                background-color: #2A2A2A;

                color: white;

                selection-background-color: #FF9900;

            }

        """)

        layout.addWidget(self.theme_combo)

        

        layout.addSpacing(20)

        

        # Sons

        sound_label = QLabel("Sons de clique:")

        sound_label.setStyleSheet("font-size: 16px; color: white;")

        layout.addWidget(sound_label)

        

        self.sound_checkbox = QPushButton("Ativar sons" if self.settings.get('sound_enabled') else "Desativar sons")

        self.sound_checkbox.setCheckable(True)

        self.sound_checkbox.setChecked(self.settings.get('sound_enabled'))

        self.sound_checkbox.clicked.connect(self.toggle_sounds)

        self.sound_checkbox.setStyleSheet(self.home_btn.styleSheet())

        layout.addWidget(self.sound_checkbox)

        

        layout.addStretch()

        

        return page

    

    def get_main_style(self):

        theme = self.current_theme

        return f"""

            #mainWidget {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 {theme['background']},
                    stop:0.3 rgba(20,20,20,0.98),
                    stop:0.7 rgba(15,15,15,0.96),
                    stop:1 rgba(10,10,10,0.95));
                border-radius: 25px;
                border: 2px solid qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(255,165,0,0.4),
                    stop:1 rgba(255,100,0,0.4));
                box-shadow: 0 15px 40px rgba(0,0,0,0.9),
                           0 0 50px rgba(255,165,0,0.1),
                           inset 0 1px 0 rgba(255,255,255,0.05);
                backdrop-filter: blur(10px);

            }}

            #sidebar {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(25,25,25,0.98),
                    stop:0.5 rgba(20,20,20,0.95),
                    stop:1 rgba(15,15,15,0.92));
                border-right: 3px solid qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 {theme['primary']},
                    stop:1 rgba(255,100,0,0.8));
                border-right-style: solid;
                box-shadow: inset -8px 0 15px rgba(255,165,0,0.3),
                           2px 0 10px rgba(255,165,0,0.2);

            }}

            #contentArea {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(15,15,15,0.98),
                    stop:0.5 rgba(12,12,12,0.96),
                    stop:1 rgba(8,8,8,0.94));
                border-radius: 20px;
                margin: 5px;

            }}

            QFrame {{
                border-radius: 20px;
                background: rgba(25,25,25,0.7);
                border: 1px solid rgba(255,165,0,0.2);

            }}

            QLabel {{
                font-family: 'Segoe UI', Arial, sans-serif;
                font-weight: 300;
                color: {theme['text']};
                text-shadow: 0 1px 2px rgba(0,0,0,0.5);

            }}

            QPushButton {{
                font-family: 'Segoe UI', Arial, sans-serif;
                font-weight: 500;
                text-transform: none;
                letter-spacing: 0.5px;

            }}

            QLineEdit {{
                border-radius: 15px;

            }}

            QProgressBar {{
                border-radius: 12px;

            }}

        """

    

    def load_theme(self):

        theme_name = self.settings.get('theme')

        self.current_theme = THEMES[theme_name]

        self.setStyleSheet(self.get_main_style())

        # Atualiza os botões

        for btn in self.menu_buttons:

            btn.color = self.current_theme['primary']

            btn.update_style()

        # Atualiza a seleção do botão ativo

        current_index = self.stacked_widget.currentIndex()

        self.update_menu_selection(current_index)

    

    def switch_page(self, index):

        # Verifica se já está nesta página

        current_index = self.stacked_widget.currentIndex()

        if current_index == index:

            return  # Já está nesta página

        

        self.play_sound("switch")

        self.update_menu_selection(index)

        

        # Troca de página imediatamente

        self.stacked_widget.setCurrentIndex(index)

        

        # Animação suave de aparecimento

        next_widget = self.stacked_widget.currentWidget()

        next_widget.setWindowOpacity(0.0)

        

        fade_in = QPropertyAnimation(next_widget, b"windowOpacity")

        fade_in.setDuration(200)

        fade_in.setStartValue(0.0)

        fade_in.setEndValue(1.0)

        fade_in.setEasingCurve(QEasingCurve.OutCubic)

        fade_in.start()

        

        # Atualiza o histórico ao navegar para a página de histórico

        if index == 1:

            QTimer.singleShot(50, self.load_history)

    

    def update_menu_selection(self, index):

        """Atualiza o destaque dos botões do menu"""

        for i, btn in enumerate(self.menu_buttons):

            if i == index:

                btn.setStyleSheet(f"""

                    QPushButton {{

                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,

                            stop:0 {self.current_theme['primary']},

                            stop:0.7 {self.lighten_color(self.current_theme['primary'])},

                            stop:1 rgba(255,255,255,0.9));

                        color: #FFFFFF;

                        border: 2px solid rgba(255,255,255,0.3);

                        border-radius: 15px;

                        font-size: 15px;

                        font-weight: 600;

                        padding: 15px 25px;

                        margin: 8px 12px;

                        box-shadow: 0 0 25px rgba(255,165,0,0.8),

                                   0 5px 15px rgba(0,0,0,0.3),

                                   inset 0 1px 0 rgba(255,255,255,0.2);

                        border-left: 5px solid #FFFFFF;

                        transition: all 0.4s cubic-bezier(0.25, 0.46, 0.45, 0.94);

                        position: relative;

                    }}

                    QPushButton:hover {{

                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,

                            stop:0 rgba(255,255,255,0.95),

                            stop:1 {self.current_theme['primary']});

                        color: {self.current_theme['primary']};

                        box-shadow: 0 0 35px rgba(255,165,0,1),

                                   0 8px 25px rgba(0,0,0,0.4),

                                   inset 0 1px 0 rgba(255,255,255,0.3);

                        transform: translateX(8px) scale(1.02);

                    }}

                    QPushButton::before {{

                        content: '';

                        position: absolute;

                        top: 0;

                        left: -5px;

                        width: 5px;

                        height: 100%;

                        background: qlineargradient(x1:0, y1:0, x2:0, y2:1,

                            stop:0 rgba(255,255,255,0.8),

                            stop:1 rgba(255,165,0,0.6));

                        border-radius: 0 3px 3px 0;

                    }}

                """)

            else:

                btn.setStyleSheet(f"""

                    QPushButton {{

                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,

                            stop:0 rgba(255,165,0,0.08),

                            stop:1 rgba(255,165,0,0.03));

                        color: rgba(255,255,255,0.7);

                        border: 1px solid rgba(255,165,0,0.15);

                        border-radius: 15px;

                        font-size: 14px;

                        font-weight: 500;

                        padding: 12px 20px;

                        margin: 6px 10px;

                        transition: all 0.4s cubic-bezier(0.25, 0.46, 0.45, 0.94);

                        backdrop-filter: blur(5px);

                    }}

                    QPushButton:hover {{

                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,

                            stop:0 rgba(255,165,0,0.25),

                            stop:0.5 rgba(255,165,0,0.4),

                            stop:1 rgba(255,255,255,0.1));

                        color: rgba(255,255,255,0.95);

                        border: 1px solid rgba(255,165,0,0.6);

                        box-shadow: 0 0 20px rgba(255,165,0,0.3),

                                   0 4px 12px rgba(0,0,0,0.2);

                        transform: translateX(5px) translateY(-1px);

                    }}

                    QPushButton:pressed {{

                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,

                            stop:0 {self.darken_color(self.current_theme['primary'])},

                            stop:1 {self.current_theme['primary']});

                        transform: translateX(3px) translateY(1px);

                        box-shadow: inset 0 2px 4px rgba(0,0,0,0.3);

                    }}

                """)

    

    def lighten_color(self, color):

        """Clareia a cor"""

        color_map = {

            '#FF9900': '#FFAA33',

            '#FF6600': '#FF7700',

            '#FF0080': '#FF3399',

            '#FFAA00': '#FFBB33',

            '#FF5500': '#FF6600'

        }

        return color_map.get(color, color)

    

    def darken_color(self, color):

        """Escurece a cor"""

        color_map = {

            '#FF9900': '#CC7700',

            '#FF6600': '#CC4400',

            '#FF0080': '#CC0066',

            '#FFAA00': '#CC8800',

            '#FF5500': '#CC3300'

        }

        return color_map.get(color, color)

    

    def play_sound(self, sound_type="click"):

        if not self.settings.get('sound_enabled'):

            return

        # Sons suaves via winsound com frequências mais altas

        try:

            import winsound

            if sound_type == "switch":

                # Som suave de transição - frequência mais alta, bem curto

                winsound.Beep(1200, 20)  # Frequência alta, muito curto

            else:

                # Som suave de clique - ainda mais alto e curto

                winsound.Beep(1500, 15)  # Muito alto, muito curto

        except:

            pass

    

    def load_video_info(self):

        url = self.url_input.text().strip()

        if not url:

            QMessageBox.warning(self, "Aviso", "Insira o link do vídeo")

            return

        

        self.play_sound("click")

        

        # Mostra carregamento

        self.video_title.setText("Carregando informações...")

        self.video_info.setText("")

        self.preview_frame.show()

        

        # Busca informações do vídeo em uma thread separada
        self.info_thread = InfoThread(self.downloader, url)
        self.info_thread.finished.connect(self.info_loaded)
        self.info_thread.error.connect(self.info_error)
        self.info_thread.start()

    def info_loaded(self, info):
        self.video_title.setText(info['title'])
        duration_min = info['duration'] // 60
        duration_sec = info['duration'] % 60
        self.video_info.setText(f"Canal: {info['uploader']} | Duração: {duration_min}:{duration_sec:02d} | Visualizações: {info['view_count']:,}")
        
        # Define a miniatura
        if info.get('thumbnail_data'):
            pixmap = QPixmap()
            pixmap.loadFromData(info['thumbnail_data'])
            self.thumbnail_label.setPixmap(pixmap)
        else:
            self.thumbnail_label.setText("Sem miniatura")
        
        self.current_video_info = info
        self.download_btn.setEnabled(True)

    def info_error(self, error_msg):
        QMessageBox.critical(self, "Erro", f"Não foi possível carregar as informações: {error_msg}")
        self.preview_frame.hide()

    

    def start_download(self):

        if not hasattr(self, 'current_video_info'):

            return

        

        self.play_sound("click")

        self.download_btn.setEnabled(False)

        self.progress_bar.show()

        self.progress_bar.setRange(0, 100)

        self.progress_bar.setValue(0)

        

        url = self.current_video_info['url']

        self.download_thread = DownloadThread(self.downloader, url)

        self.download_thread.progress.connect(self.update_progress)

        self.download_thread.finished.connect(self.download_finished)

        self.download_thread.error.connect(self.download_error)

        self.download_thread.start()

    

    def update_progress(self, d):

        if 'total_bytes' in d and d['total_bytes']:
            percent = int(d['downloaded_bytes'] / d['total_bytes'] * 100)
            self.progress_bar.setValue(percent)

    

    def download_finished(self, video_path):

        self.progress_bar.setValue(100)

        QTimer.singleShot(500, lambda: self.progress_bar.hide())

        self.download_btn.setEnabled(True)

        

        # Baixa a miniatura

        if hasattr(self, 'current_video_info') and self.current_video_info.get('thumbnail'):

            thumb_path = self.downloader.download_thumbnail(

                self.current_video_info['thumbnail'],

                self.current_video_info['title']

            )

        else:

            thumb_path = None

        

        # Adiciona ao histórico

        self.db.add_to_history(

            self.current_video_info['title'],

            self.current_video_info['url'],

            video_path,

            thumb_path or "",

            self.current_video_info.get('duration', 0),

            self.current_video_info.get('uploader', '')

        )

        

        QMessageBox.information(self, "Sucesso", f"Vídeo baixado com sucesso!\n{video_path}")

        self.load_history()

    

    def download_error(self, error_msg):

        self.progress_bar.hide()

        self.download_btn.setEnabled(True)

        QMessageBox.critical(self, "Erro", f"Erro ao baixar: {error_msg}")

    

    def show_other_options(self):

        self.play_sound("click")

        QMessageBox.information(self, "Другое", "Дополнительные опции будут добавлены позже")

    

    def load_history(self):

        # Limpa o histórico atual

        for i in reversed(range(self.history_layout.count())):

            item = self.history_layout.itemAt(i)

            if item is not None:

                widget = item.widget()

                if widget is not None:

                    widget.setParent(None)

                else:

                    # Remove elementos que não são widgets (ex: stretch)

                    self.history_layout.removeItem(item)

        

        history = self.db.get_history()

        

        if not history:

            no_history = QLabel("Histórico vazio")

            no_history.setStyleSheet("font-size: 16px; color: #666666;")

            no_history.setAlignment(Qt.AlignCenter)

            self.history_layout.addWidget(no_history)

        else:

            for item in history:

                frame = QFrame()

                frame.setStyleSheet("""

                    QFrame {

                        background: qlineargradient(x1:0, y1:0, x2:0, y2:1,

                            stop:0 rgba(38,38,38,0.98),

                            stop:0.5 rgba(32,32,32,0.96),

                            stop:1 rgba(26,26,26,0.94));

                        border-radius: 18px;

                        border: 2px solid qlineargradient(x1:0, y1:0, x2:1, y2:0,

                            stop:0 rgba(255,165,0,0.4),

                            stop:1 rgba(255,100,0,0.4));

                        box-shadow: 0 6px 20px rgba(0,0,0,0.4),

                                   0 0 25px rgba(255,165,0,0.08),

                                   inset 0 1px 0 rgba(255,255,255,0.05);

                        margin: 10px 0;

                        transition: all 0.4s cubic-bezier(0.25, 0.46, 0.45, 0.94);

                    }

                    QFrame:hover {

                        border-color: rgba(255,165,0,0.8);

                        box-shadow: 0 8px 25px rgba(0,0,0,0.5),

                                   0 0 35px rgba(255,165,0,0.15),

                                   inset 0 1px 0 rgba(255,255,255,0.08);

                        transform: translateY(-3px) scale(1.01);

                    }

                """)

                frame_layout = QHBoxLayout(frame)

                frame_layout.setContentsMargins(15, 15, 15, 15)

                

                # Miniatura

                if item['thumbnail_path'] and Path(item['thumbnail_path']).exists():

                    thumb_label = QLabel()

                    pixmap = QPixmap(item['thumbnail_path'])

                    thumb_label.setPixmap(pixmap.scaled(120, 80, Qt.KeepAspectRatio, Qt.SmoothTransformation))

                    frame_layout.addWidget(thumb_label)

                

                # Informações
                info_layout = QVBoxLayout()
                title_label = QLabel(item['title'])
                title_label.setStyleSheet("font-size: 16px; font-weight: bold; color: white;")
                title_label.setWordWrap(True)
                info_layout.addWidget(title_label)
                
                date_label = QLabel(f"Baixado em: {item['download_date'][:10]}")
                date_label.setStyleSheet("font-size: 12px; color: #CCCCCC;")
                info_layout.addWidget(date_label)
                
                info_layout.addStretch()
                frame_layout.addLayout(info_layout, 1)
                
                # Botão de exclusão
                delete_btn = TitleButton("×")
                delete_btn.setFixedSize(25, 25)
                delete_btn.setStyleSheet(delete_btn.styleSheet().replace("#333333", "rgba(200, 0, 0, 0.5)"))
                delete_btn.clicked.connect(lambda checked, i=item['id']: self.delete_history_item(i))
                frame_layout.addWidget(delete_btn)
                
                self.history_layout.addWidget(frame)

        

        self.history_layout.addStretch()

    

    def change_theme(self):

        theme_key = self.theme_combo.currentData()

        self.settings.set('theme', theme_key)

        self.load_theme()

        self.play_sound("click")

    

    def toggle_sounds(self):
        enabled = self.sound_checkbox.isChecked()
        self.settings.set('sound_enabled', enabled)
        self.sound_checkbox.setText("Ativar sons" if not enabled else "Desativar sons")
        self.play_sound("click")

    def delete_history_item(self, item_id):
        reply = QMessageBox.question(self, 'Excluir', 'Tem certeza que deseja remover este item do histórico?',
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            self.db.delete_from_history(item_id)
            self.load_history()
            self.play_sound("click")

    def open_download_folder(self):
        self.play_sound("click")
        os.startfile(self.downloader.download_path)

    

    def toggle_maximize(self):

        if self.isMaximized():

            self.showNormal()

        else:

            self.showMaximized()





def main():

    app = QApplication(sys.argv)

    app.setStyle('Fusion')

    

    window = MainWindow()

    window.show()

    

    sys.exit(app.exec_())





if __name__ == "__main__":

    main()

