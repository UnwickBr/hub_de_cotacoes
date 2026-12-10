"""Front web do bot de câmbio (euro, dólar e real): API em Flask + página com gráficos (Plotly).

    python servidor.py            # abre http://localhost:8050 no navegador
    python servidor.py --sem-navegador

Enquanto estiver rodando, coleta cotação e notícias a cada INTERVALO_MIN minutos e
dispara os mesmos alertas do `bot.py monitorar`.
"""
import math
import sys
import threading
import time
import webbrowser
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import plotly
from flask import Flask, abort, jsonify, redirect, request, send_file, send_from_directory

import analise
import bot
import db
import dicas
import fontes
import imigracao
import noticias
import vistos
from config import BANCO, INTERVALO_MIN, MOEDAS, PAR_CRUZADO, PAR_PRINCIPAL, PARES

PORTA = 8050
WEB = Path(__file__).with_name("web")
IMAGENS = BANCO.parent / "imagens"   # cache das fotos das notícias
PLOTLY_JS = Path(plotly.__file__).parent / "package_data" / "plotly.min.js"

app = Flask(__name__)
_trava = threading.Lock()
_cache = {"chave": None, "dados": None}
_estado_alertas = {}
_ultima_coleta = {"quando": None, "erro": None}
_intraday = {"quando": None, "erro": None}
_imig = {"quando": None, "erro": None}

INTERVALOS_MIN = (1, 5, 15, 30, 60)      # filtros do gráfico por minuto
JANELAS_H = (1, 3, 6, 12, 24, 72)


# ------------------------------------------------------------------ utilidades

def _limpo(v):
    """Converte NaN/numpy para algo que o JSON aceita."""
    if isinstance(v, (list, tuple)):
        return [_limpo(x) for x in v]
    if isinstance(v, dict):
        return {k: _limpo(x) for k, x in v.items()}
    if isinstance(v, (np.floating, float)):
        return None if math.isnan(v) or math.isinf(v) else round(float(v), 5)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, (pd.Timestamp, datetime)):
        return v.strftime("%Y-%m-%d %H:%M")
    return v


def _var(s, dias):
    return (s.iloc[-1] / s.iloc[-1 - dias] - 1) * 100 if len(s) > dias else None


def _serie_nota(s, inicio=90):
    """Nota técnica (sem notícias) de cada dia: mostra como o sinal evoluiu."""
    datas, notas = [], []
    for i in range(inicio, len(s)):
        datas.append(s.index[i])
        notas.append(analise._componentes(s.iloc[: i + 1])["nota"])
    return {"datas": datas, "nota": notas}


# ------------------------------------------------------------------ montagem dos dados

def _bloco_moeda(moeda, cot, df_not, df_not4):
    """Tudo o que o painel mostra sobre uma moeda comprada com reais."""
    m = MOEDAS[moeda]
    col = noticias.COLUNA[moeda]
    termo, n_termo = noticias.termometro(df_not4, moeda)
    preco, derivado, atraso = bot.preco_vigente(moeda)
    a = bot.analisar_agora(moeda)
    s = analise.serie_diaria(cot[m["par"]])
    mensal = s.resample("ME").agg(["mean", "min", "max"])
    df_v, resumo = analise.validar(cot[m["par"]])

    sent = []
    if not df_not.empty:
        dn = df_not.assign(dia=df_not["publicada"].dt.strftime("%Y-%m-%d"))
        for dia, g in dn.groupby("dia"):
            sent.append({"dia": dia, "alta": int((g[col] > 0).sum()), "baixa": int((g[col] < 0).sum()),
                         "saldo": float(g[col].sum())})

    com, tur = cot[m["par"]].iloc[-1], cot[m["turismo"]].iloc[-1]
    spread = (tur["venda"] / com["venda"] - 1) * 100

    # dados para as regras de dicas: fatores mais citados nas manchetes que puxam no mesmo sentido do índice
    fatores = Counter()
    if not df_not4.empty and termo:
        for _, n in df_not4[(df_not4[col] * termo) > 0].iterrows():
            fatores.update(t.strip() for t in (n["termos"] or "").split(",") if t.strip())
    teste = {} if resumo is None else resumo["var_media_15d"].to_dict()
    conselhos = dicas.gerar(
        m["nome"].lower(), m["simbolo"], preco, a.nota, a.faixa_7d,
        s.rolling(90, min_periods=30).quantile(0.2).iloc[-1], spread, termo, n_termo,
        [f for f, _ in fatores.most_common(3)], derivado, atraso, teste)

    return {
        "nome": m["nome"], "simbolo": m["simbolo"], "par": m["par"], "turismo": m["turismo"],
        "preco": preco, "derivado": derivado, "atraso_min": atraso,
        "spread_turismo": spread,
        "conselhos": conselhos,
        "recomendacao": {
            "texto": a.recomendacao, "nota": a.nota, "motivos": a.motivos,
            "faixa_7d": list(a.faixa_7d), "componentes": a.componentes,
            "percentil_90d": a.percentil_90d * 100,
        },
        "indice_noticias": termo, "n_noticias": n_termo,
        "sentimento_diario": sent,
        "nota_historica": _serie_nota(s),
        "mensal": {"datas": [d.strftime("%Y-%m") for d in mensal.index],
                   "media": mensal["mean"].tolist(), "min": mensal["min"].tolist(),
                   "max": mensal["max"].tolist()},
        "validacao": None if resumo is None else {
            "faixas": resumo.reset_index().to_dict("records"),
            "correlacao": df_v["nota"].corr(df_v["var_futura_%"]),
            "dias": len(df_v),
            "pontos": {"nota": df_v["nota"].tolist(), "var": df_v["var_futura_%"].tolist(),
                       "datas": list(df_v["data"])},
        },
    }


def montar_painel():
    cot = {par: db.ler_cotacoes(par) for par in PARES}
    df_not, df_not4 = db.ler_noticias(dias=7), db.ler_noticias(dias=4)
    chave = tuple(int(df["ts"].max()) for df in cot.values())
    chave += (len(df_not), len(db.ler_sinais(500)))
    chave += tuple(round(noticias.termometro(df_not4, mo)[0], 2) for mo in MOEDAS)  # decai com o tempo
    if _cache["chave"] == chave:
        return {**_cache["dados"], "ultima_coleta": _ultima_coleta}

    ts_max = max(int(df["ts"].max()) for df in cot.values())
    pares, series = {}, {}
    for par, nome in PARES.items():
        df = cot[par]
        u = df.iloc[-1]
        s = analise.serie_diaria(df)
        j90 = s.iloc[-90:]
        r = analise.rsi(s)
        pares[par] = {
            "nome": nome, "venda": u["venda"], "compra": u["compra"],
            "variacao_dia": u["variacao"], "maxima_dia": u["maxima"], "minima_dia": u["minima"],
            "data_hora": u["data_hora"], "atraso_min": (ts_max - int(u["ts"])) / 60,
            "var_7d": _var(s, 7), "var_30d": _var(s, 30), "var_1a": (s.iloc[-1] / s.iloc[0] - 1) * 100,
            "min_90d": j90.min(), "max_90d": j90.max(), "media_30d": s.iloc[-30:].mean(),
            "min_1a": s.min(), "min_1a_data": s.idxmin(), "max_1a": s.max(), "max_1a_data": s.idxmax(),
            "percentil_90d": (j90 < s.iloc[-1]).mean() * 100, "rsi": r.iloc[-1],
            "precos_90d": j90.tolist(),
        }
        series[par] = {
            "datas": list(s.index), "preco": s.tolist(),
            "mm30": s.rolling(30).mean().tolist(),
            "p20": s.rolling(90, min_periods=30).quantile(0.2).tolist(),
            "p80": s.rolling(90, min_periods=30).quantile(0.8).tolist(),
            "rsi": r.tolist(),
        }

    sinais = db.ler_sinais(100)
    dados = {
        "gerado_em": datetime.now(),
        "moedas": {mo: _bloco_moeda(mo, cot, df_not, df_not4) for mo in MOEDAS},
        "par_cruzado": PAR_CRUZADO,
        "pares": pares,
        "series": series,
        "noticias": [
            {"quando": n.publicada, "titulo": n.titulo, "fonte": n.fonte, "link": n.link,
             "eur": n.pontuacao or 0, "usd": n.pontuacao_usd or 0, "termos": n.termos}
            for n in df_not.itertuples()
        ],
        "sinais": sinais[["par", "data_hora", "cotacao", "nota", "recomendacao"]].to_dict("records"),
    }
    dados = _limpo(dados)
    _cache.update(chave=chave, dados=dados)
    return {**dados, "ultima_coleta": _ultima_coleta}


def coletar_agora():
    with _trava:
        try:
            bot.ciclo(_estado_alertas)  # coleta, grava sinal e dispara alertas
            _ultima_coleta.update(quando=datetime.now().strftime("%d/%m %H:%M"), erro=None)
        except Exception as e:
            _ultima_coleta.update(quando=datetime.now().strftime("%d/%m %H:%M"),
                                  erro=f"{e.__class__.__name__}: {e}")
        coletar_imigracao()


def coletar_imigracao():
    """Aba de imigração: independente do câmbio, um erro aqui não afeta a cotação."""
    try:
        _, erros = imigracao.coletar()
        _imig.update(quando=datetime.now().strftime("%d/%m %H:%M"), erro="; ".join(erros) or None)
    except Exception as e:
        _imig.update(quando=datetime.now().strftime("%d/%m %H:%M"), erro=f"{e.__class__.__name__}: {e}")


def _laco_coleta():
    while True:
        coletar_agora()
        time.sleep(INTERVALO_MIN * 60)


# ------------------------------------------------------------------ intradiário (minuto a minuto)

def _velas(s, minutos):
    """Agrupa os pontos em intervalos de `minutos`: abertura, máxima, mínima e fechamento."""
    v = s.resample(f"{minutos}min", label="left", closed="left").ohlc().dropna()
    n = s.resample(f"{minutos}min", label="left", closed="left").count()
    return {"datas": list(v.index), "abre": v["open"].tolist(), "max": v["high"].tolist(),
            "min": v["low"].tolist(), "fecha": v["close"].tolist(), "pontos": n.reindex(v.index).tolist()}


def _resumo(s):
    return {"ultimo": s.iloc[-1], "primeiro": s.iloc[0], "min": s.min(), "max": s.max(),
            "min_hora": s.idxmin(), "max_hora": s.idxmax(),
            "var": (s.iloc[-1] / s.iloc[0] - 1) * 100, "atualizado": s.index[-1].strftime("%d/%m %H:%M:%S"),
            "ticks": len(s)}


def montar_intraday(par, horas, minutos):
    par_euro = MOEDAS["EUR"]["par"]
    com_calc = par == par_euro
    par_yahoo = par + fontes.SUFIXO_YAHOO if par in fontes.YAHOO else None
    pares = [par] + ([par_yahoo] if par_yahoo else []) + ([MOEDAS["USD"]["par"], PAR_CRUZADO] if com_calc else [])
    fim = db.ultimo_ts_intraday(pares)
    base = {"par": par, "horas": horas, "minutos": minutos, "coleta": _intraday, "series": {}}
    if not fim:
        return base
    df = db.ler_intraday(pares, fim - horas * 3600)
    df["dt"] = pd.to_datetime(df["ts"] - 3 * 3600, unit="s")  # horário de Brasília (UTC−3)
    series = {}
    direto = df[df["par"] == par].set_index("dt")["venda"]
    if len(direto):
        series["direto"] = direto
    yahoo = df[df["par"] == par_yahoo].set_index("dt")["venda"] if par_yahoo else []
    if len(yahoo):  # fonte reserva independente
        series["yahoo"] = yahoo
    elif com_calc:  # sem Yahoo: euro = dólar em reais × euro em dólares, no mesmo instante
        u = df[df["par"] == MOEDAS["USD"]["par"]][["dt", "venda"]]
        x = df[df["par"] == PAR_CRUZADO][["dt", "venda"]]
        if len(u) and len(x):
            m = pd.merge_asof(u, x, on="dt", direction="nearest", tolerance=pd.Timedelta("2h"),
                              suffixes=("_usd", "_x")).dropna()
            if len(m):
                series["calculado"] = pd.Series((m["venda_usd"] * m["venda_x"]).values, index=m["dt"])
    base["series"] = {k: {**_velas(s, minutos), "resumo": _resumo(s)} for k, s in series.items()}
    u = db.ultimo_intraday(par)  # pode ser anterior à janela escolhida
    if u:
        quando = pd.Timestamp(u[0] - 3 * 3600, unit="s")  # horário de Brasília
        base["ultimo_direto"] = {"quando": quando.strftime("%d/%m %H:%M"), "valor": u[1]}
    return _limpo(base)


def _coletar_intraday(completo, com_yahoo=False, dias_yahoo=1):
    """completo: busca os últimos 100 pontos de cada par (cobre buracos); senão só a cotação atual.
    com_yahoo: busca também o Yahoo (reserva), que já vem minuto a minuto. Uma fonte com erro não
    impede a outra de ser gravada."""
    linhas, erros = [], []
    try:
        if completo:
            for par in PARES:
                linhas += fontes.recentes(par)
        else:
            linhas += list(fontes.cotacao_atual().values())
    except Exception as e:
        erros.append(f"AwesomeAPI: {e.__class__.__name__}")
    if com_yahoo:
        for par in fontes.YAHOO:
            try:
                linhas += fontes.yahoo(par, dias_yahoo)
            except Exception as e:
                erros.append(f"Yahoo {par}: {e.__class__.__name__}")
    db.salvar_intraday(linhas)
    _intraday["erro"] = "; ".join(erros) or None


def _laco_intraday():
    i = 0
    while True:
        try:
            _coletar_intraday(i % 10 == 0, com_yahoo=i % 5 == 0, dias_yahoo=5 if i == 0 else 1)
            if i % 1440 == 0:
                db.podar_intraday()
        except Exception as e:
            _intraday["erro"] = f"{e.__class__.__name__}: {e}"
        _intraday["quando"] = datetime.now().strftime("%H:%M:%S")
        i += 1
        time.sleep(60)


# ------------------------------------------------------------------ rotas

@app.get("/")
def inicio():
    return send_from_directory(WEB, "index.html", max_age=0)


PAISES_JORNAL = {"espanha": "ES", "portugal": "PT"}


@app.get("/imigracao")
def pagina_imigracao():
    return redirect("/imigracao/espanha")


@app.get("/imigracao/vistos")
def pagina_vistos():
    return send_from_directory(WEB, "vistos.html", max_age=0)


@app.get("/api/vistos")
def api_vistos():
    return jsonify(vistos.painel(imigracao.ler(30)))


@app.get("/imigracao/<pais>")
def pagina_jornal(pais):
    if pais not in PAISES_JORNAL:
        abort(404)
    return send_from_directory(WEB, "jornal.html", max_age=0)


@app.get("/web/<path:arquivo>")
def estaticos(arquivo):
    # max_age=0: o navegador sempre confere se há versão nova (evita JS/CSS velhos em cache)
    return send_from_directory(WEB, arquivo, max_age=0)


@app.get("/plotly.min.js")
def plotly_js():
    return send_file(PLOTLY_JS, mimetype="application/javascript", max_age=86400)


@app.get("/api/painel")
def api_painel():
    try:
        return jsonify(montar_painel())
    except ValueError as e:  # histórico ainda vazio
        return jsonify({"erro": str(e)}), 503


@app.get("/api/intraday")
def api_intraday():
    par = request.args.get("par", PAR_PRINCIPAL)
    horas = request.args.get("horas", 6, type=int)
    minutos = request.args.get("min", 5, type=int)
    if par not in PARES or horas not in JANELAS_H or minutos not in INTERVALOS_MIN:
        return jsonify({"erro": "parâmetro inválido"}), 400
    return jsonify(montar_intraday(par, horas, minutos))


@app.get("/api/imigracao")
def api_imigracao():
    dias = request.args.get("dias", 7, type=int)
    pais = request.args.get("pais", "ES")
    if dias not in (7, 30, 90) or pais not in PAISES_JORNAL.values():
        return jsonify({"erro": "parâmetro inválido"}), 400
    df = imigracao.ler(dias)
    df = df[df["pais"].str.contains(pais)]
    outro = imigracao.ler(dias)
    return jsonify({
        "pais": pais, "dias": dias, "coleta": _imig,
        "temas": list(imigracao.TEMAS),
        "manchetes": len(df),
        "outro_pais": int((~outro["pais"].str.contains(pais)).sum()),
        "historias": imigracao.historias(df),
    })


def _tipo_imagem(cab):
    """Tipo da imagem pelos primeiros bytes do arquivo."""
    if cab.startswith(bytes([0xFF, 0xD8])):
        return "image/jpeg"
    if cab.startswith(bytes([0x89]) + b"PNG"):
        return "image/png"
    if cab[:4] == b"RIFF" and cab[8:12] == b"WEBP":
        return "image/webp"
    if cab.startswith(b"GIF"):
        return "image/gif"
    return "application/octet-stream"


@app.get("/img")
def imagem_noticia():
    """Entrega a foto de uma notícia pelo servidor (a rede pode bloquear o navegador de buscá-la).
    Só serve imagens gravadas no banco: não é um proxy aberto."""
    import hashlib
    url = request.args.get("u", "")
    base = url.split("&w=")[0]
    with db.conexao() as con:
        imigracao._preparar(con)
        if not con.execute("SELECT 1 FROM noticias_imigracao WHERE imagem = ? LIMIT 1", (base,)).fetchone():
            abort(404)
    IMAGENS.mkdir(parents=True, exist_ok=True)
    arq = IMAGENS / hashlib.sha1(url.encode()).hexdigest()
    if not arq.exists():
        try:
            r = fontes.requests.get(url, headers=imigracao.NAVEGADOR, timeout=(5, 15))
            r.raise_for_status()
            if not r.headers.get("content-type", "").startswith("image/") or len(r.content) > 5_000_000:
                abort(404)
            arq.write_bytes(r.content)
        except Exception:
            abort(404)
    return send_file(arq, mimetype=_tipo_imagem(arq.read_bytes()[:12]), max_age=86400 * 7)


@app.post("/api/imigracao/atualizar")
def api_imigracao_atualizar():
    coletar_imigracao()
    return jsonify(_imig)


@app.post("/api/atualizar")
def api_atualizar():
    coletar_agora()
    return jsonify(_ultima_coleta)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    import socket
    with socket.socket() as sk:
        if sk.connect_ex(("127.0.0.1", PORTA)) == 0:  # já está rodando: só abre o painel
            print("O bot já está rodando; abrindo o painel.")
            webbrowser.open(f"http://localhost:{PORTA}")
            sys.exit(0)
    if db.ler_cotacoes(PAR_PRINCIPAL).empty:
        print("Primeira execução: baixando histórico...")
        bot.coletar()
    threading.Thread(target=_laco_coleta, daemon=True).start()
    threading.Thread(target=_laco_intraday, daemon=True).start()
    url = f"http://localhost:{PORTA}"
    print(f"Painel em {url}  (Ctrl+C para parar)")
    if "--sem-navegador" not in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=PORTA, debug=False)
