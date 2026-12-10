@echo off
title Bot do Euro - deixe esta janela aberta
cd /d "%~dp0"
echo Bot do Euro: painel em http://localhost:8050
echo Coletando cotacao e noticias a cada 30 min. Feche esta janela para parar.
echo.
python servidor.py
pause
