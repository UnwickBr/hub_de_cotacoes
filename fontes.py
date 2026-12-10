"""Coleta de cotações (AwesomeAPI) e de notícias (RSS)."""
import html
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests

from config import FEEDS, PARES

try:  # usa os certificados do Windows (necessário em redes corporativas com proxy HTTPS)
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

API = "https://economia.awesomeapi.com.br/json"
BRASILIA = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019
CABECALHO = {"User-Agent": "Mozilla/5.0 (cotacao-euro-bot)"}


def _cab_awesome():
    """Com a chave gratuita da AwesomeAPI (variável AWESOMEAPI_KEY), o limite é só seu: 100 mil consultas/mês."""
    chave = os.getenv("AWESOMEAPI_KEY")
    return {**CABECALHO, "x-api-key": chave} if chave else CABECALHO


def _ts_para_texto(ts):
    return datetime.fromtimestamp(int(ts), BRASILIA).strftime("%Y-%m-%d %H:%M:%S")


def _linha(par, item, origem):
    ts = int(item["timestamp"])
    return {
        "par": par,
        "ts": ts,
        "data_hora": _ts_para_texto(ts),
        "compra": float(item["bid"]),
        "venda": float(item["ask"]),
        "maxima": float(item.get("high") or item["bid"]),
        "minima": float(item.get("low") or item["bid"]),
        "variacao": float(item.get("pctChange") or 0),
        "origem": origem,
    }


def cotacao_atual():
    """Retorna {par: linha} com a cotação mais recente de cada par.

    Se a AwesomeAPI recusar (ex.: 429, limite de consultas), usa o Yahoo para os pares que ele tem
    (euro, dólar e euro em dólares; o turismo fica com o último valor guardado)."""
    try:
        r = requests.get(f"{API}/last/{','.join(PARES)}", headers=_cab_awesome(), timeout=20)
        r.raise_for_status()
        dados = r.json()
        return {par: _linha(par, dados[par.replace("-", "")], "live") for par in PARES}
    except Exception:
        reserva = cotacao_yahoo()
        if not reserva:
            raise
        return reserva


def cotacao_yahoo():
    """Cotação atual pelo Yahoo (preço médio entre compra e venda), no mesmo formato da AwesomeAPI."""
    saida = {}
    for par, simbolo in YAHOO.items():
        try:
            r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{simbolo}",
                             params={"interval": "1d", "range": "1d"}, headers=CABECALHO, timeout=15)
            r.raise_for_status()
            m = r.json()["chart"]["result"][0]["meta"]
            preco, ant, ts = float(m["regularMarketPrice"]), m.get("chartPreviousClose"), int(m["regularMarketTime"])
        except Exception:
            continue
        saida[par] = {"par": par, "ts": ts, "data_hora": _ts_para_texto(ts), "compra": preco, "venda": preco,
                      "maxima": float(m.get("regularMarketDayHigh") or preco),
                      "minima": float(m.get("regularMarketDayLow") or preco),
                      "variacao": (preco / ant - 1) * 100 if ant else 0.0, "origem": "yahoo"}
    return saida


def historico(par, dias=360):
    """Histórico diário (a API devolve até ~360 dias). Se a AwesomeAPI recusar, usa o Yahoo
    para os pares que ele tem (o turismo só existe na AwesomeAPI)."""
    try:
        r = requests.get(f"{API}/daily/{par}/{dias}", headers=_cab_awesome(), timeout=30)
        r.raise_for_status()
        return [_linha(par, item, "historico") for item in r.json()]
    except Exception:
        if par not in YAHOO:
            raise
        return historico_yahoo(par)


def historico_yahoo(par):
    """Último ano, um ponto por dia (fechamento do Yahoo: preço médio entre compra e venda)."""
    r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{YAHOO[par]}",
                     params={"interval": "1d", "range": "1y"}, headers=CABECALHO, timeout=20)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    linhas, ant = [], None
    for ts, f, h, lo in zip(res.get("timestamp") or [], q["close"], q["high"], q["low"]):
        if not f:
            continue
        linhas.append({"par": par, "ts": int(ts), "data_hora": _ts_para_texto(ts), "compra": float(f), "venda": float(f),
                       "maxima": float(h or f), "minima": float(lo or f),
                       "variacao": (f / ant - 1) * 100 if ant else 0.0, "origem": "historico"})
        ant = f
    return linhas


def recentes(par, n=100):
    """Últimas cotações do dia, ponto a ponto (a API devolve no máximo 100)."""
    r = requests.get(f"{API}/{par}/{n}", headers=_cab_awesome(), timeout=20)
    r.raise_for_status()
    return [_linha(par, item, "intraday") for item in r.json()]


# Yahoo Finance: fonte reserva, independente da AwesomeAPI, com histórico minuto a minuto.
# O preço é o negociado (meio entre compra e venda), não o de venda como na AwesomeAPI.
YAHOO = {"EUR-BRL": "EURBRL=X", "USD-BRL": "BRL=X", "EUR-USD": "EURUSD=X"}
SUFIXO_YAHOO = ":yahoo"


def yahoo(par, dias=1):
    """Cotações por minuto do Yahoo. Linhas com par 'EUR-BRL:yahoo' (compra = venda = preço)."""
    r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{YAHOO[par]}",
                     params={"interval": "1m", "range": f"{dias}d"}, headers=CABECALHO, timeout=20)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    fechamentos = res["indicators"]["quote"][0]["close"]
    return [{"par": par + SUFIXO_YAHOO, "ts": int(ts), "compra": float(v), "venda": float(v)}
            for ts, v in zip(res.get("timestamp") or [], fechamentos) if v]


# ---------------------------------------------------------------- notícias

def _limpar(texto):
    texto = html.unescape(re.sub(r"<[^>]+>", " ", texto or ""))
    return re.sub(r"\s+", " ", texto).strip()


def _data(texto):
    """Aceita RFC 822 (padrão RSS) e 'YYYY-MM-DD HH:MM:SS' (Investing, em UTC)."""
    texto = (texto or "").strip()
    try:
        return parsedate_to_datetime(texto).astimezone(BRASILIA)
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(texto).replace(tzinfo=timezone.utc).astimezone(BRASILIA)
    except ValueError:
        return None


def _ler_feed(nome, url):
    r = requests.get(url, headers=CABECALHO, timeout=20)
    r.raise_for_status()
    raiz = ET.fromstring(r.content)
    itens = []
    for item in raiz.iter("item"):
        titulo = _limpar(item.findtext("title"))
        link = (item.findtext("link") or "").strip()
        if not titulo or not link:
            continue
        fonte = nome
        fonte_tag = item.find("source")
        if fonte_tag is not None and fonte_tag.text:
            fonte = fonte_tag.text.strip()
            titulo = re.sub(rf"\s+-\s+{re.escape(fonte)}$", "", titulo)
        pub = _data(item.findtext("pubDate"))
        if pub is None:
            continue
        itens.append({
            "titulo": titulo,
            "link": link,
            "fonte": fonte,
            "publicada": pub.strftime("%Y-%m-%d %H:%M:%S"),
            "resumo": _limpar(item.findtext("description"))[:400],
        })
    return itens


def noticias():
    """Lê todos os feeds. Retorna (lista de notícias, lista de erros)."""
    from concurrent.futures import ThreadPoolExecutor

    def ler(item):
        try:
            return _ler_feed(*item), None
        except Exception as e:  # um feed fora do ar não deve parar o bot
            return [], e

    with ThreadPoolExecutor(max_workers=8) as ex:  # todos os feeds ao mesmo tempo
        resultados = list(ex.map(ler, FEEDS.items()))
    todas, erros, vistos = [], [], set()
    for nome, (itens, erro) in zip(FEEDS, resultados):
        if erro is not None:
            erros.append(f"{nome}: {erro.__class__.__name__}")
            continue
        for n in itens:
            chave = n["titulo"].lower()
            if chave not in vistos:
                vistos.add(chave)
                todas.append(n)
    return todas, erros
