"""Armazenamento em SQLite: cotações, notícias e sinais emitidos."""
import sqlite3
from contextlib import contextmanager

import pandas as pd

from config import BANCO

ESQUEMA = """
CREATE TABLE IF NOT EXISTS cotacoes (
    par        TEXT NOT NULL,
    ts         INTEGER NOT NULL,       -- unix timestamp da cotação
    data_hora  TEXT NOT NULL,          -- 'YYYY-MM-DD HH:MM:SS' (horário de Brasília)
    compra     REAL NOT NULL,          -- bid
    venda      REAL NOT NULL,          -- ask (o que você paga ao comprar euro)
    maxima     REAL,
    minima     REAL,
    variacao   REAL,                   -- % no dia
    origem     TEXT DEFAULT 'live',    -- live | historico
    PRIMARY KEY (par, ts)
);
CREATE TABLE IF NOT EXISTS noticias (
    link       TEXT PRIMARY KEY,
    titulo     TEXT NOT NULL,
    fonte      TEXT,
    publicada  TEXT,                   -- ISO
    coletada   TEXT DEFAULT (datetime('now','localtime')),
    pontuacao  REAL,                   -- >0 pressiona euro para CIMA, <0 para BAIXO
    termos     TEXT,
    resumo     TEXT,
    pontuacao_usd REAL                 -- mesmo sentido, para o dólar
);
CREATE TABLE IF NOT EXISTS intraday (     -- cotações minuto a minuto (a API só guarda as últimas 100)
    par        TEXT NOT NULL,
    ts         INTEGER NOT NULL,
    compra     REAL NOT NULL,
    venda      REAL NOT NULL,
    PRIMARY KEY (par, ts)
);
CREATE TABLE IF NOT EXISTS sinais (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    par         TEXT DEFAULT 'EUR-BRL',
    data_hora   TEXT DEFAULT (datetime('now','localtime')),
    cotacao     REAL,
    nota        REAL,
    recomendacao TEXT,
    resumo      TEXT
);
"""


@contextmanager
def conexao():
    BANCO.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(BANCO)
    try:
        con.executescript(ESQUEMA)
        _migrar(con)
        yield con
        con.commit()
    finally:
        con.close()


def _migrar(con):
    """Acrescenta colunas novas em bancos criados por versões anteriores."""
    for tabela, coluna, tipo in [("noticias", "pontuacao_usd", "REAL"),
                                 ("sinais", "par", "TEXT DEFAULT 'EUR-BRL'")]:
        existentes = {c[1] for c in con.execute(f"PRAGMA table_info({tabela})")}
        if coluna not in existentes:
            con.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")


def salvar_cotacoes(linhas):
    """linhas: lista de dicts com as chaves da tabela cotacoes. Retorna quantas eram novas."""
    with conexao() as con:
        antes = con.total_changes
        con.executemany(
            """INSERT OR IGNORE INTO cotacoes
               (par, ts, data_hora, compra, venda, maxima, minima, variacao, origem)
               VALUES (:par, :ts, :data_hora, :compra, :venda, :maxima, :minima, :variacao, :origem)""",
            linhas,
        )
        return con.total_changes - antes


def links_conhecidos(links):
    """Quais destes links já estão no banco (para avisar só notícias realmente novas)."""
    links = list(links)
    if not links:
        return set()
    with conexao() as con:
        marcas = ",".join("?" * len(links))
        return {r[0] for r in con.execute(f"SELECT link FROM noticias WHERE link IN ({marcas})", links)}


def salvar_noticias(noticias):
    with conexao() as con:
        antes = con.total_changes
        con.executemany(
            """INSERT OR IGNORE INTO noticias (link, titulo, fonte, publicada, pontuacao, pontuacao_usd, termos, resumo)
               VALUES (:link, :titulo, :fonte, :publicada, :pontuacao, :pontuacao_usd, :termos, :resumo)""",
            noticias,
        )
        return con.total_changes - antes


def reclassificar(classificar):
    """Aplica as regras atuais a todas as notícias guardadas."""
    with conexao() as con:
        linhas = con.execute("SELECT link, titulo, COALESCE(resumo, '') FROM noticias").fetchall()
        for link, titulo, resumo in linhas:
            p_eur, p_usd, termos = classificar(titulo, resumo) or (0.0, 0.0, [])
            con.execute("UPDATE noticias SET pontuacao = ?, pontuacao_usd = ?, termos = ? WHERE link = ?",
                        (p_eur, p_usd, ", ".join(termos), link))


def salvar_sinal(par, cotacao, nota, recomendacao, resumo):
    with conexao() as con:
        con.execute(
            "INSERT INTO sinais (par, cotacao, nota, recomendacao, resumo) VALUES (?,?,?,?,?)",
            (par, cotacao, nota, recomendacao, resumo),
        )


def ultimo_sinal(par):
    with conexao() as con:
        return con.execute(
            "SELECT data_hora, cotacao, nota, recomendacao FROM sinais WHERE par = ? ORDER BY id DESC LIMIT 1",
            (par,),
        ).fetchone()


def ler_cotacoes(par):
    with conexao() as con:
        df = pd.read_sql_query(
            "SELECT * FROM cotacoes WHERE par = ? ORDER BY ts", con, params=(par,)
        )
    df["data_hora"] = pd.to_datetime(df["data_hora"])
    return df


def ler_noticias(dias=7):
    with conexao() as con:
        df = pd.read_sql_query(
            """SELECT * FROM noticias
               WHERE publicada >= datetime('now', '-3 hours', ?)
               ORDER BY publicada DESC""",
            con, params=(f"-{dias} days",),
        )
    df["publicada"] = pd.to_datetime(df["publicada"])
    return df


def ler_sinais(limite=200):
    with conexao() as con:
        return pd.read_sql_query(
            "SELECT * FROM sinais ORDER BY id DESC LIMIT ?", con, params=(limite,)
        )


def salvar_intraday(linhas):
    """linhas: dicts com par, ts, compra, venda. Retorna quantas eram novas."""
    with conexao() as con:
        antes = con.total_changes
        con.executemany("INSERT OR IGNORE INTO intraday (par, ts, compra, venda) VALUES (:par, :ts, :compra, :venda)",
                        linhas)
        return con.total_changes - antes


def ler_intraday(pares, desde_ts):
    with conexao() as con:
        marcas = ",".join("?" * len(pares))
        return pd.read_sql_query(
            f"SELECT par, ts, compra, venda FROM intraday WHERE par IN ({marcas}) AND ts >= ? ORDER BY ts",
            con, params=(*pares, int(desde_ts)))


def ultimo_ts_intraday(pares):
    with conexao() as con:
        marcas = ",".join("?" * len(pares))
        return con.execute(f"SELECT MAX(ts) FROM intraday WHERE par IN ({marcas})", list(pares)).fetchone()[0]


def podar_intraday(dias=30):
    """Mantém só os últimos `dias` de pontos por minuto (o histórico diário fica em cotacoes)."""
    with conexao() as con:
        con.execute("DELETE FROM intraday WHERE ts < strftime('%s','now') - ?", (dias * 86400,))


def ultimo_intraday(par):
    """(ts, venda) da cotação mais recente gravada de um par, ou None."""
    with conexao() as con:
        return con.execute("SELECT ts, venda FROM intraday WHERE par = ? ORDER BY ts DESC LIMIT 1", (par,)).fetchone()
