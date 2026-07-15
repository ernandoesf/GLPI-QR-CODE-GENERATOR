@echo off
chcp 65001 > nul
echo =======================================================
echo    COMPILADOR AUTOMÁTICO E PREPARAÇÃO DE SEGURANÇA
echo =======================================================
echo.

:: 1. Limpar pastas antigas e cache
echo [1/4] A limpar compilações antigas e cache...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist Gerador_Etiquetas_GLPI.spec del /f /q Gerador_Etiquetas_GLPI.spec
echo OK!
echo.

:: 2. Validar se o ficheiro correto está ativo
echo [2/4] A validar o código-fonte...
findstr /i "ctk" glpi_qr_generator.py > nul
if %errorlevel% equ 0 (
    color 0C
    echo =======================================================
    echo ⚠️ ALERTA: O ficheiro glpi_qr_generator.py ainda contém "ctk"!
    echo O erro "NameError: name 'ctk' is not defined" VAI CONTINUAR.
    echo.
    echo Por favor, substitua o conteúdo de "glpi_qr_generator.py"
    echo pelo novo código correto de Tkinter antes de continuar.
    echo =======================================================
    pause
    exit
) else (
    echo OK! Código validado (Sem vestígios de ctk!).
)
echo.

:: 3. Instalar e atualizar dependências
echo [3/4] A garantir que as dependências estão instaladas...
pip install requests reportlab qrcode[pil] Pillow pyinstaller --upgrade
echo.

:: 4. Gerar Executável Limpo
echo [4/4] A compilar o executável (aguarde um momento)...
pyinstaller --clean --onefile --noconsole --name="Gerador_Etiquetas_GLPI" glpi_qr_generator.py

if %errorlevel% equ 0 (
    echo.
    echo =======================================================
    echo ✨ EXECUTÁVEL GERADO COM SUCESSO!
    echo O seu novo programa sem erros está em: dist\Gerador_Etiquetas_GLPI.exe
    echo =======================================================
) else (
    echo.
    echo ❌ Ocorreu um erro durante a compilação do PyInstaller.
    echo Verifique os logs acima.
)
echo.
pause