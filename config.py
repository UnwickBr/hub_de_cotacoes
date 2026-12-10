"""Configurações do bot de câmbio: euro, dólar e real."""
import os
from pathlib import Path

PASTA = Path(__file__).parent
BANCO = PASTA / "dados" / "cotacao.db"

# Pares acompanhados (AwesomeAPI). "T" no fim = turismo (espécie/cartão)
PARES = {
    "EUR-BRL": "Euro comercial",
    "EUR-BRLT": "Euro turismo",
    "USD-BRL": "Dólar comercial",
    "USD-BRLT": "Dólar turismo",
    "EUR-USD": "Euro em dólares",
}

# Moedas que você compra com reais. Cada uma tem nota de compra própria.
MOEDAS = {
    "EUR": {"nome": "Euro", "simbolo": "€", "par": "EUR-BRL", "turismo": "EUR-BRLT"},
    "USD": {"nome": "Dólar", "simbolo": "US$", "par": "USD-BRL", "turismo": "USD-BRLT"},
}
PAR_CRUZADO = "EUR-USD"    # liga as três moedas: euro em reais = dólar em reais × euro em dólares
PAR_PRINCIPAL = "EUR-BRL"

# Intervalo do monitoramento contínuo (minutos)
INTERVALO_MIN = 30

# Feeds de notícias (RSS). Google Notícias aceita qualquer busca.
def _google(q, lingua="pt-BR", pais="BR"):
    from urllib.parse import quote
    ceid = f"{pais}:{'pt-419' if lingua == 'pt-BR' else 'en'}"
    return f"https://news.google.com/rss/search?q={quote(q)}+when:3d&hl={lingua}&gl={pais}&ceid={ceid}"

FEEDS = {
    "Google: euro real": _google("euro real câmbio"),
    "Google: dólar real": _google("dólar real câmbio"),
    "Google: Copom Selic": _google("Copom Selic"),
    "Google: BCE juros": _google("BCE juros Lagarde"),
    "Google: fiscal Brasil": _google("fiscal arcabouço Haddad"),
    "Google: ECB euro": _google("ECB euro rates", "en-US", "US"),
    "Google: Fed dólar": _google("Fed juros dólar Powell"),
    "Google: Fed rates": _google("Fed rates dollar Powell", "en-US", "US"),
    "InfoMoney": "https://www.infomoney.com.br/feed/",
    "Investing BR": "https://br.investing.com/rss/news_1.rss",
    "Investing Forex": "https://br.investing.com/rss/news_301.rss",
}

# Notificações na bandeja do Windows. Para desligar: set NOTIFICAR_WINDOWS=0
NOTIFICAR_WINDOWS = os.getenv("NOTIFICAR_WINDOWS", "1") != "0"

# Alertas no Telegram (opcional). Defina as variáveis de ambiente para ativar.
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# Alertas de preço-alvo: avisa quando o comercial ficar abaixo do valor (0 = desligado)
PRECO_ALVO = {
    "EUR": float(os.getenv("PRECO_ALVO_EURO", "0") or 0),
    "USD": float(os.getenv("PRECO_ALVO_DOLAR", "0") or 0),
}
