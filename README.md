# YouTube Downloader Pro (Python)

Aplicativo desktop (interface **Qt6 / PySide6**, visual Material 3) para **baixar** vídeos do YouTube com `yt-dlp` e **converter** para **MP4** ou **MP3** com **FFmpeg**.

## Requisitos

- Python 3.10+
- **PySide6** (instalado junto com as dependências abaixo)
- **FFmpeg** instalado e disponível no `PATH` (necessário para MP3 e para juntar vídeo+áudio)
  - Teste no terminal: `ffmpeg -version`

## Instalação

No PowerShell, dentro desta pasta:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Como usar (desenvolvimento)

```powershell
python main.py
```

## Funcionalidades

- Download de vídeos (**MP4**) e extração de áudio (**MP3**, 128–320 kbps)
- Seleção de qualidade: `best`, `1080p`, `720p`, `480p`, `360p`, `worst`
- **Analisar** a URL antes de baixar (título, canal, duração e tamanho aproximado)
- Fila/playlist com status por item
- **Cancelar** download em andamento
- Barra de progresso com porcentagem, velocidade e tempo restante
- Histórico em SQLite com busca, abertura do arquivo/pasta e cópia de URL
- Menu **Tema** no cabeçalho: aparência **Sistema / Claro / Escuro** e 6 **cores de destaque** (Vermelho, Laranja, Rosa, Roxo, Azul, Verde), salvas nas preferências
- **Atualizações automáticas** via GitHub Releases (verifica ao abrir o app e se auto-substitui)
- Suporte opcional a `cookies.txt` (para vídeos restritos)
- Modo compatibilidade (alternativa para erros de formato/HTTP 403)

## Onde ficam os dados

| Dado | Local |
|---|---|
| Histórico | `%LOCALAPPDATA%\YouTubeDownloaderPro\history.db` |
| Preferências | `%LOCALAPPDATA%\YouTubeDownloaderPro\settings.json` |
| Downloads | `%USERPROFILE%\Videos\YouTube Downloader Pro` (padrão, alterável na interface) |

Versões antigas gravavam `history.db`/`settings.json` ao lado do script ou em `dist\downloads` — esses arquivos são migrados automaticamente na primeira execução.

## Atualizações automáticas (GitHub Releases)

O app verifica, ao iniciar, se existe uma **release mais nova** no repositório configurado e oferece um botão *Atualizar agora* — que baixa o novo `.exe`, espera o app fechar, substitui o executável e reabre na versão nova. Não usa `git`: apenas a API REST pública do GitHub (`urllib`).

### 1. Configurar o repositório

Abra `core.py` e ajuste as duas constantes do topo:

```python
APP_VERSION = "1.1.0"                     # suba esta versão a cada release
GITHUB_REPO = "Foxy556/yt-downloader"     # "usuario/repositorio"
```

O repositório já está apontado para <https://github.com/Foxy556/yt-downloader>. Deixar `GITHUB_REPO = ""` desativa a verificação (o botão explica que falta configurar).

### 2. Publicar uma atualização

1. Suba a versão em `APP_VERSION` (ex.: `1.1.0` → `1.2.0`)
2. Gere o executável: `.\build.bat`
3. Crie uma release no GitHub com a tag igual à versão (ex.: `v1.2.0`)
4. Anexe `dist\YouTube_Downloader_Pro.exe` como **asset** da release
5. Publique a release

Regras que o verificador usa:

- A release consultada é a **latest** (`/releases/latest`) — releases em rascunho/pré-release são ignoradas
- A comparação é numérica (`1.2.0 > 1.10.0`? não: `1.10.0 > 1.2.0`)
- O asset preferido é um `.exe` cujo nome contenha `pro` (ex.: `YouTube_Downloader_Pro.exe`)
- Rodando pelo código-fonte (`python main.py`) o app só avisa; a troca automática acontece no `.exe`

### 3. Botão e opção

No cabeçalho do app há **Verificar atualizações** e a opção *Verificar atualizações ao iniciar* (salva nas preferências).

## Gerar executável (.exe)

```powershell
.\build.bat
```

O executável será gerado em `dist\YouTube_Downloader_Pro.exe`. Detalhes em [BUILD.md](BUILD.md).

## Observações

- O `.exe` é standalone (não precisa de Python), mas **FFmpeg continua sendo necessário** no sistema.
- `cookies.txt` contém credenciais de sessão: **não versione nem compartilhe** esse arquivo (já está no `.gitignore`).
- Se aparecer erro de formato, tente ligar/desligar o *Modo compatibilidade*.
- Rodar os testes: `python -m unittest test_integration -v`
