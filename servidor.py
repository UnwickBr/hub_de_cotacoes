"""Front web do bot de câmbio (euro, dólar e real): API em Flask + página com gráficos (Plotly).

    python servidor.py            # abre http://localhost:8050 no navegador
    python servidor.py --sem-navegador

Enquanto estiver rodando, coleta cotação e notícias a cada INTERVALO_MIN minutos e
dispara os mesmos alertas do `bot.py monitorar`.

Na nuvem (Vercel) não há processo sempre ligado: a coleta roda sob demanda, quando alguém abre
o painel e os dados estão velhos, e uma vez por dia pelo cron (/api/cron). O banco é Postgres
(variável DATABASE_URL) e o acesso pede senha (variável PAINEL_SENHA).
"""
import hashlib
import hmac
import json
import math
import os
import sys
import threading
import time
import webbrowser
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from flask import Flask, Response, abort, jsonify, make_response, redirect, request, send_file, send_from_directory

# horário de Brasília em qualquer servidor (UTC−3, sem horário de verão desde 2019)
if hasattr(time, "tzset"):
    os.environ["TZ"] = "<-03>3"
    time.tzset()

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
PLOTLY_JS = WEB / "vendor" / "plotly.min.js"   # cópia local: não depende do pacote plotly
NUVEM = bool(os.getenv("VERCEL"))
SENHA = os.getenv("PAINEL_SENHA", "")
CRON_SECRET = os.getenv("CRON_SECRET", "")

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET") or hashlib.sha256(("radar:" + SENHA).encode()).hexdigest()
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

    com = cot[m["par"]].iloc[-1]
    tem_tur = m["turismo"] in cot   # o turismo só vem da AwesomeAPI; pode faltar se ela estiver recusando
    spread = (cot[m["turismo"]].iloc[-1]["venda"] / com["venda"] - 1) * 100 if tem_tur else None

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
        "nome": m["nome"], "simbolo": m["simbolo"], "par": m["par"], "turismo": m["turismo"] if tem_tur else None,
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
    cot = {par: df for par, df in cot.items() if len(df)}
    faltam = [PARES[p] for p in (MOEDAS["EUR"]["par"], MOEDAS["USD"]["par"], PAR_CRUZADO) if p not in cot]
    if faltam:
        raise ValueError("Ainda sem cotações de " + ", ".join(faltam) + ". Clique em Atualizar em alguns minutos.")
    df_not, df_not4 = db.ler_noticias(dias=7), db.ler_noticias(dias=4)
    chave = tuple(int(df["ts"].max()) for df in cot.values())
    chave += (len(df_not), len(db.ler_sinais(500)))
    chave += tuple(round(noticias.termometro(df_not4, mo)[0], 2) for mo in MOEDAS)  # decai com o tempo
    if _cache["chave"] == chave:
        return {**_cache["dados"], "ultima_coleta": _estado("coleta_cambio", _ultima_coleta)}

    ts_max = max(int(df["ts"].max()) for df in cot.values())
    pares, series = {}, {}
    for par, nome in PARES.items():
        if par not in cot:
            continue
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
    return {**dados, "ultima_coleta": _estado("coleta_cambio", _ultima_coleta)}


def _registrar(chave, estado, erro):
    estado.update(quando=datetime.now().strftime("%d/%m %H:%M"), erro=erro)
    try:
        db.gravar_controle(chave, time.time())
        db.gravar_controle(chave + ":estado", json.dumps(estado))
    except Exception:
        pass


def _estado(chave, estado):
    """Último estado de uma coleta: da memória (no PC) ou do banco (na nuvem)."""
    if NUVEM:
        try:
            v = db.ler_controle(chave + ":estado")
            if v:
                return json.loads(v)
        except Exception:
            pass
    return estado


def coletar_cambio():
    with _trava:
        try:
            bot.ciclo(_estado_alertas)  # coleta, grava sinal e dispara alertas
            _registrar("coleta_cambio", _ultima_coleta, None)
        except Exception as e:
            _registrar("coleta_cambio", _ultima_coleta, f"{e.__class__.__name__}: {e}")


def coletar_agora():
    coletar_cambio()
    coletar_imigracao()


def coletar_imigracao(max_paginas=8):
    """Aba de imigração: independente do câmbio, um erro aqui não afeta a cotação."""
    try:
        _, erros = imigracao.coletar(max_paginas=max_paginas, rapido=NUVEM)
        _registrar("coleta_imig", _imig, "; ".join(erros) or None)
    except Exception as e:
        _registrar("coleta_imig", _imig, f"{e.__class__.__name__}: {e}")


def _sob_demanda(chave, minutos, funcao):
    """Na nuvem: roda a coleta se a última passou de `minutos`. No PC, os laços já cuidam disso."""
    if not NUVEM:
        return
    try:
        if db.minutos_desde(chave) >= minutos:
            db.gravar_controle(chave, time.time())   # marca antes: evita duas coletas ao mesmo tempo
            funcao()
    except Exception as e:
        app.logger.warning("coleta %s falhou: %s", chave, e)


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
    base = {"par": par, "horas": horas, "minutos": minutos, "coleta": _estado("coleta_intraday", _intraday), "series": {}}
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


def _coletar_intraday(completo, com_yahoo=False, dias_yahoo=1, so_yahoo=False):
    """completo: busca os últimos 100 pontos de cada par (cobre buracos); senão só a cotação atual.
    com_yahoo: busca também o Yahoo (reserva), que já vem minuto a minuto. Uma fonte com erro não
    impede a outra de ser gravada."""
    linhas, erros = [], []
    try:
        if so_yahoo:
            pass
        elif completo:
            for par in PARES:
                linhas += fontes.recentes(par)
        else:
            linhas += list(fontes.cotacao_atual().values())
    except Exception as e:
        erros.append(f"AwesomeAPI: {e.__class__.__name__}")
    if com_yahoo:
        if dias_yahoo >= 5:
            db.gravar_controle("yahoo_5d", time.time())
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


# ------------------------------------------------------------------ senha

LIVRES = ("/login", "/logout", "/api/cron")


def _token():
    return hmac.new(app.secret_key.encode(), b"ok", "sha256").hexdigest()


@app.before_request
def exigir_senha():
    if NUVEM and not db.PG:
        return ("Falta configurar o banco: crie um Postgres (ex.: Neon) no painel da Vercel e "
                "defina a variável DATABASE_URL. Veja a seção \"Publicar na Vercel\" do README."), 503
    if NUVEM and not SENHA:
        return "Falta definir a variável PAINEL_SENHA no painel da Vercel (o painel não fica aberto sem senha).", 503
    if not SENHA or request.path.startswith(LIVRES):
        return None
    if hmac.compare_digest(request.cookies.get("radar_acesso", ""), _token()):
        return None
    if request.path.startswith("/api/") or request.path in ("/img", "/plotly.min.js"):
        return jsonify({"erro": "faça login"}), 401
    return redirect(f"/login?volta={request.full_path.rstrip('?')}")


PAGINA_LOGIN = """<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Entrar · Radar do Câmbio</title>
<style>html,body{margin:0;height:100%;background:#08090b;color:#f2efe8;font-family:system-ui,sans-serif}
main{min-height:100%;display:grid;place-items:center}form{width:min(340px,90vw);display:grid;gap:14px}
h1{font-weight:400;font-size:28px;margin:0}p{margin:0;color:rgba(242,239,232,.6);font-size:14px}
input{padding:12px 14px;border-radius:12px;border:1px solid rgba(242,239,232,.2);background:#111317;color:inherit;font:inherit}
button{padding:12px;border:0;border-radius:999px;background:#dcc28a;color:#08090b;font:inherit;font-weight:600;cursor:pointer}
.erro{color:#ff7d6e}</style></head><body><main><form method="post">
<h1>Radar do Câmbio</h1><p>Painel privado. Digite a senha.</p>{erro}
<input type="password" name="senha" autocomplete="current-password" aria-label="Senha" autofocus required>
<input type="hidden" name="volta" value="{volta}"><button type="submit">Entrar</button></form></main></body></html>"""


@app.route("/login", methods=["GET", "POST"])
def login():
    from html import escape
    volta = request.values.get("volta", "/")
    if not volta.startswith("/") or volta.startswith("//"):
        volta = "/"
    if request.method == "POST":
        if SENHA and hmac.compare_digest(request.form.get("senha", ""), SENHA):
            r = make_response(redirect(volta))
            r.set_cookie("radar_acesso", _token(), max_age=60 * 60 * 24 * 30, httponly=True,
                         secure=NUVEM, samesite="Lax")
            return r
        time.sleep(1)  # atrasa tentativas seguidas
        return PAGINA_LOGIN.replace("{erro}", '<p class="erro">Senha incorreta.</p>').replace("{volta}", escape(volta)), 401
    return PAGINA_LOGIN.replace("{erro}", "").replace("{volta}", escape(volta))


@app.get("/logout")
def logout():
    r = make_response(redirect("/login"))
    r.delete_cookie("radar_acesso")
    return r


# ------------------------------------------------------------------ cron (nuvem)

@app.get("/api/cron")
def api_cron():
    """Chamado pelo agendador da Vercel. Exige o CRON_SECRET (a Vercel envia no cabeçalho)."""
    if not CRON_SECRET or not hmac.compare_digest(request.headers.get("Authorization", ""), f"Bearer {CRON_SECRET}"):
        return jsonify({"erro": "não autorizado"}), 401
    coletar_cambio()
    _coletar_intraday(True, com_yahoo=True, dias_yahoo=5)
    db.podar_intraday()
    coletar_imigracao(max_paginas=4)
    return jsonify({"cambio": _ultima_coleta, "imigracao": _imig})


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
    _sob_demanda("coleta_cambio", 30, coletar_cambio)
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
    # na nuvem: o Yahoo (minuto a minuto) a cada 2 min; a AwesomeAPI só a cada 10 min, para não
    # estourar o limite dela (os servidores da Vercel são compartilhados com outros projetos)
    _sob_demanda("coleta_yahoo", 2, lambda: _coletar_intraday(False, com_yahoo=True, so_yahoo=True,
                                                               dias_yahoo=5 if db.minutos_desde("yahoo_5d") > 1440 else 1))
    _sob_demanda("coleta_intraday", 10, lambda: _coletar_intraday(False))
    return jsonify(montar_intraday(par, horas, minutos))


@app.get("/api/imigracao")
def api_imigracao():
    dias = request.args.get("dias", 7, type=int)
    pais = request.args.get("pais", "ES")
    if dias not in (7, 30, 90) or pais not in PAISES_JORNAL.values():
        return jsonify({"erro": "parâmetro inválido"}), 400
    _sob_demanda("coleta_imig", 30, lambda: coletar_imigracao(max_paginas=4))
    df = imigracao.ler(dias)
    df = df[df["pais"].str.contains(pais)]
    outro = imigracao.ler(dias)
    return jsonify({
        "pais": pais, "dias": dias, "coleta": _estado("coleta_imig", _imig),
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
        if not con.execute("SELECT 1 FROM noticias_imigracao WHERE imagem = ? LIMIT 1", (base,)).fetchone():
            abort(404)
    if NUVEM:
        try:
            r = fontes.requests.get(url, headers=imigracao.NAVEGADOR, timeout=(5, 15))
            r.raise_for_status()
        except Exception:
            abort(404)
        if not r.headers.get("content-type", "").startswith("image/") or len(r.content) > 5_000_000:
            abort(404)
        return Response(r.content, mimetype=_tipo_imagem(r.content[:12]),
                        headers={"Cache-Control": "private, max-age=604800"})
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
    coletar_imigracao(max_paginas=4 if NUVEM else 8)
    return jsonify(_imig)


@app.post("/api/atualizar")
def api_atualizar():
    coletar_cambio() if NUVEM else coletar_agora()   # na nuvem cada requisição tem tempo limitado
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
