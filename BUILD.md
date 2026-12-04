# Guia de Build — gerar o executável (.exe)

Transforma o aplicativo Python em um executável Windows standalone com PyInstaller.

## Pré-requisitos

1. Python 3.10+
2. FFmpeg instalado e no `PATH` (necessário para MP3 e merge)
3. Dependências instaladas:

```powershell
pip install -r requirements.txt
```

## Método 1: script automatizado (recomendado)

```powershell
.\build.bat
```

O script:
- instala PyInstaller/yt-dlp se estiverem faltando
- limpa `build\` e o `.exe` anterior (sem apagar os `.spec`)
- roda `pyinstaller --clean --noconfirm YouTube_Downloader_Pro.spec`

## Método 2: comando manual

```powershell
pyinstaller --clean --noconfirm YouTube_Downloader_Pro.spec
```

## Resultado

```
dist\YouTube_Downloader_Pro.exe
```

O `.spec` usa `console=False` (app sem janela de console) e `upx=False` (evita antivírus reclamando).

## Tamanho

~20–200 MB, pois inclui o runtime do Python e o `yt-dlp` embutido.

## Distribuição

Basta entregar `YouTube_Downloader_Pro.exe` e avisar que **FFmpeg** precisa estar instalado.

Opções para distribuir FFmpeg junto:
1. Instruir o usuário a instalar o FFmpeg separadamente
2. Empacotar `ffmpeg.exe` (`binaries` no `.spec`) — aumenta bastante o tamanho
3. Criar um instalador (Inno Setup, NSIS) que instale o FFmpeg

## Ícone

Coloque um `.ico` na pasta e altere no spec:

```python
icon='seu_icone.ico',
```

## Troubleshooting

| Problema | Solução |
|---|---|
| `PyInstaller não encontrado` | `pip install pyinstaller` |
| `Módulo não encontrado` | `pip install -r requirements.txt` |
| Executável abre e fecha | Trocar `console=False` por `console=True` no `.spec` e rodar pelo terminal para ver o erro |
| Erro de FFmpeg no MP3 | Instalar o FFmpeg e adicionar ao `PATH` |

## Testes

```powershell
python -m unittest test_integration -v
```
