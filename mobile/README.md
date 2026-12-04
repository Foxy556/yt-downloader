# YT Downloader — app Android (Flutter)

Versão mobile do YouTube Downloader, feita em **Flutter/Dart** para celular e tablet Android.

Diferente da versão desktop, **não usa Python nem backend**: a extração das faixas do YouTube é
feita em Dart pelo [`youtube_explode_dart`](https://pub.dev/packages/youtube_explode_dart) e o
arquivo é gravado com streams nativas do Dart.

## Requisitos

- Flutter 3.24+ (testado com 3.50.1 / Dart 3.14)
- JDK 17
- Android SDK (platform-tools, platforms;android-36, build-tools;36.0.0)

## Build neste computador

A toolchain (Flutter 3.50.1, JDK 17, Android SDK 36) foi instalada em `D:\yt_toolchain` —
**fora** da pasta do projeto, porque o caminho `D:\Códigos\...` tem acento e o compilador de
shaders do Flutter falha com caminhos não-ASCII no Windows.

Antes de qualquer comando do Flutter:

```bash
source /d/yt_toolchain/env.sh
```

Isso define `JAVA_HOME`, `ANDROID_HOME` e coloca `flutter`, `adb` e `java` no `PATH`.

## Gerar o APK

Use **sempre** o script. Ele copia o projeto para um caminho **ASCII** (`D:\yt_mobile_build`),
compila lá e traz o APK de volta:

```bash
./build_apk.sh            # APK release
./build_apk.sh --debug    # APK debug (mais rápido)
# saída: build/app/outputs/flutter-apk/app-release.apk
```

Por que não chamar `flutter build apk` direto aqui? Além do compilador de shaders, o compilador
AOT do Dart (`gen_snapshot`) e o cache incremental do Kotlin **não leem caminhos com acento** no
Windows — a build falha com `Unable to read file: D:\C?digos\...\app.dill` e
`Could not close incremental caches`. O script contorna isso sem mexer no código.
(Se o projeto for movido para um caminho sem acento, `flutter build apk --release` funciona normal.)

## Instalar no tablet (conectado por USB com depuração ativada)

```bash
source /d/yt_toolchain/env.sh
adb devices -l                                        # confirme o aparelho
adb install -r build/app/outputs/flutter-apk/app-release.apk
```

Na primeira conexão, aceite o aviso "Permitir depuração USB" na tela do tablet.

## Funcionalidades

- Baixar **vídeo MP4** (vídeo + áudio na mesma faixa, até 720p — sem reencode)
- Baixar **áudio M4A** (sem reencode)
- Analisar o link antes de baixar (título, canal, duração, miniatura)
- Barra de progresso com porcentagem, velocidade e tamanho
- Cancelar download em andamento
- Fila para baixar vários links em sequência, com status por item
- Histórico local com busca, abrir, compartilhar e remover
- Tema claro/escuro seguindo o sistema

## Onde ficam os arquivos

Pasta privada do app em armazenamento externo:

```
/storage/emulated/0/Android/data/com.ytdownloader.yt_downloader_mobile/files/YTDownloader/
```

De lá é possível abrir o arquivo no player padrão ou **compartilhar** (menu do histórico) para
salvar na galeria, no Google Drive, etc.

## Limitações conhecidas

- **MP3 não é gerado**: transcodificar no aparelho exigiria FFmpeg embutido (pacotes oficiais
  foram descontinuados). O app entrega **M4A**, que toca em qualquer player Android.
- O Android só permite vídeo até 720p em uma faixa única com áudio. 1080p+ vem em faixas
  separadas e precisaria de FFmpeg para juntar.
- Vídeos com restrição de idade/região podem exigir cookies/PO token, que o app não envia.

## Testes

```bash
flutter test
flutter analyze
```
