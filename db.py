"""Armazenamento: cotações, notícias, sinais, cotações por minuto e notícias de imigração.

Dois bancos, o mesmo código:
- no PC: SQLite em dados/cotacao.db (padrão);
- na nuvem (Vercel): Postgres, quando existe a variável DATABASE_URL (ou POSTGRES_URL).

As consultas são escritas no dialeto do SQLite; _sql() as traduz para o Postgres.
"""
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pandas as pd

from config import BANCO

DATABASE_URL = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
PG = bool(DATABASE_URL)
BRASILIA = timezone(timedelta(hours=-3))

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
    publicada  TEXT,                   -- horário de Brasília
    coletada   TEXT,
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
    data_hora   TEXT,
    cotacao     REAL,
    nota        REAL,
    recomendacao TEXT,
    resumo      TEXT
);
CREATE TABLE IF NOT EXISTS noticias_imigracao (
    link       TEXT PRIMARY KEY,
    titulo     TEXT NOT NULL,
    fonte      TEXT,
    publicada  TEXT,                    -- horário de Brasília
    pais       TEXT,                    -- ES | PT | ES,PT
    temas      TEXT,                    -- separados por vírgula
    coletada   TEXT,
    resumo     TEXT,
    imagem     TEXT
);
CREATE TABLE IF NOT EXISTS controle (     -- quando cada coleta rodou (na nuvem não há memória entre requisições)
    chave      TEXT PRIMARY KEY,
    valor      TEXT
);
"""

# colunas criadas por versões antigas do programa: (tabela, coluna, tipo)
MIGRACOES = [("noticias", "pontuacao_usd", "REAL"), ("sinais", "par", "TEXT DEFAULT 'EUR-BRL'"),
             ("noticias_imigracao", "resumo", "TEXT"), ("noticias_imigracao", "imagem", "TEXT")]


def agora_brasilia():
    return datetime.now(BRASILIA).strftime("%Y-%m-%d %H:%M:%S")


def _corte(dias):
    """Data/hora de Brasília de `dias` atrás, no mesmo formato gravado nas tabelas."""
    return (datetime.now(BRASILIA) - timedelta(days=dias)).strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------- tradução SQLite -> Postgres

def _sql(q):
    if not PG:
        return q
    ignora = "INSERT OR IGNORE INTO" in q
    q = q.replace("INSERT OR IGNORE INTO", "INSERT INTO")
    q = re.sub(r"(?<![:\w]):([a-zA-Z_]\w*)", r"%(\1)s", q)   # :nome -> %(nome)s
    q = q.replace("?", "%s")
    if ignora:
        q = q.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
    return q


def _esquema_pg():
    q = ESQUEMA.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
    q = q.replace("INTEGER NOT NULL", "BIGINT NOT NULL").replace("REAL", "DOUBLE PRECISION")
    return re.sub(r"--[^\n]*", "", q)


class _Con:
    """Mesma interface para os dois bancos: execute, executemany, total_changes."""

    def __init__(self, con):
        self.con = con
        self._mudancas = 0

    def execute(self, q, params=()):
        if not PG:
            return self.con.execute(q, params)
        cur = self.con.cursor()
        cur.execute(_sql(q), params)
        self._mudancas += max(cur.rowcount, 0)
        return cur

    def executemany(self, q, linhas):
        linhas = list(linhas)
        if not linhas:
            return None
        if not PG:
            return self.con.executemany(q, linhas)
        cur = self.con.cursor()
        cur.executemany(_sql(q), linhas)
        self._mudancas += max(cur.rowcount, 0)
        return cur

    @property
    def total_changes(self):
        return self.con.total_changes if not PG else self._mudancas

    def ler(self, q, params=()):
        """DataFrame com o resultado da consulta."""
        if not PG:
            return pd.read_sql_query(q, self.con, params=params)
        cur = self.execute(q, params)
        cols = [c.name for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


_pg = {"con": None, "pronto": False}


def _conexao_pg():
    import psycopg
    con = _pg["con"]
    if con is None or con.closed:
        # prepare_threshold=None: sem consultas preparadas, que quebram no pooler (PgBouncer) do Neon e do Supabase
        con = psycopg.connect(DATABASE_URL, autocommit=True, connect_timeout=15, prepare_threshold=None)
        _pg["con"] = con
    if not _pg["pronto"]:
        with con.cursor() as cur:
            for comando in filter(str.strip, _esquema_pg().split(";")):
                cur.execute(comando)
            for tabela, coluna, tipo in MIGRACOES:
                cur.execute(f"ALTER TABLE {tabela} ADD COLUMN IF NOT EXISTS {coluna} {tipo.replace('REAL', 'DOUBLE PRECISION')}")
        _pg["pronto"] = True
    return con


_sqlite_pronto = set()


@contextmanager
def conexao():
    if PG:
        try:
            con = _conexao_pg()
        except Exception:
            _pg["con"] = None          # conexão caiu (o banco na nuvem dorme): tenta uma vez de novo
            con = _conexao_pg()
        try:
            yield _Con(con)
        except Exception:
            if con.closed or con.broken:
                _pg["con"] = None
            raise
        return
    BANCO.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(BANCO, timeout=15)
    try:
        if str(BANCO) not in _sqlite_pronto:
            con.executescript(ESQUEMA)
            for tabela, coluna, tipo in MIGRACOES:
                existentes = {c[1] for c in con.execute(f"PRAGMA table_info({tabela})")}
                if coluna not in existentes:
                    con.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")
            _sqlite_pronto.add(str(BANCO))
        yield _Con(con)
        con.commit()
    finally:
        con.close()


# ---------------------------------------------------------------- controle das coletas

def ler_controle(chave):
    with conexao() as con:
        r = con.execute("SELECT valor FROM controle WHERE chave = ?", (chave,)).fetchone()
        return r[0] if r else None


def gravar_controle(chave, valor):
    with conexao() as con:
        if PG:
            con.execute("INSERT INTO controle (chave, valor) VALUES (?, ?) "
                        "ON CONFLICT (chave) DO UPDATE SET valor = EXCLUDED.valor", (chave, str(valor)))
        else:
            con.execute("INSERT OR REPLACE INTO controle (chave, valor) VALUES (?, ?)", (chave, str(valor)))


def minutos_desde(chave):
    """Minutos desde a última vez que a coleta `chave` rodou (infinito se nunca rodou)."""
    v = ler_controle(chave)
    return (time.time() - float(v)) / 60 if v else float("inf")


# ---------------------------------------------------------------- cotações, notícias e sinais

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
    linhas = [{**n, "coletada": agora_brasilia()} for n in noticias]
    with conexao() as con:
        antes = con.total_changes
        con.executemany(
            """INSERT OR IGNORE INTO noticias (link, titulo, fonte, publicada, coletada, pontuacao, pontuacao_usd, termos, resumo)
               VALUES (:link, :titulo, :fonte, :publicada, :coletada, :pontuacao, :pontuacao_usd, :termos, :resumo)""",
            linhas,
        )
        return con.total_changes - antes


def reclassificar(classificar):
    """Aplica as regras atuais às notícias guardadas (numa só ida ao banco)."""
    with conexao() as con:
        linhas = con.execute("SELECT link, titulo, COALESCE(resumo, '') FROM noticias").fetchall()
        novos = []
        for link, titulo, resumo in linhas:
            p_eur, p_usd, termos = classificar(titulo, resumo) or (0.0, 0.0, [])
            novos.append((p_eur, p_usd, ", ".join(termos), link))
        con.executemany("UPDATE noticias SET pontuacao = ?, pontuacao_usd = ?, termos = ? WHERE link = ?", novos)


def salvar_sinal(par, cotacao, nota, recomendacao, resumo):
    with conexao() as con:
        con.execute(
            "INSERT INTO sinais (par, data_hora, cotacao, nota, recomendacao, resumo) VALUES (?,?,?,?,?,?)",
            (par, agora_brasilia(), cotacao, nota, recomendacao, resumo),
        )


def ultimo_sinal(par):
    with conexao() as con:
        return con.execute(
            "SELECT data_hora, cotacao, nota, recomendacao FROM sinais WHERE par = ? ORDER BY id DESC LIMIT 1",
            (par,),
        ).fetchone()


def ler_cotacoes(par):
    with conexao() as con:
        df = con.ler("SELECT * FROM cotacoes WHERE par = ? ORDER BY ts", (par,))
    df["data_hora"] = pd.to_datetime(df["data_hora"])
    return df


def ler_noticias(dias=7):
    with conexao() as con:
        df = con.ler("SELECT * FROM noticias WHERE publicada >= ? ORDER BY publicada DESC", (_corte(dias),))
    df["publicada"] = pd.to_datetime(df["publicada"])
    return df


def ler_sinais(limite=200):
    with conexao() as con:
        return con.ler("SELECT * FROM sinais ORDER BY id DESC LIMIT ?", (limite,))


# ---------------------------------------------------------------- cotações por minuto

def salvar_intraday(linhas):
    """linhas: dicts com par, ts, compra, venda. Retorna quantas eram novas."""
    linhas = [{k: n[k] for k in ("par", "ts", "compra", "venda")} for n in linhas]
    with conexao() as con:
        antes = con.total_changes
        con.executemany("INSERT OR IGNORE INTO intraday (par, ts, compra, venda) VALUES (:par, :ts, :compra, :venda)",
                        linhas)
        return con.total_changes - antes


def ler_intraday(pares, desde_ts):
    with conexao() as con:
        marcas = ",".join("?" * len(pares))
        return con.ler(f"SELECT par, ts, compra, venda FROM intraday WHERE par IN ({marcas}) AND ts >= ? ORDER BY ts",
                       (*pares, int(desde_ts)))


def ultimo_ts_intraday(pares):
    with conexao() as con:
        marcas = ",".join("?" * len(pares))
        return con.execute(f"SELECT MAX(ts) FROM intraday WHERE par IN ({marcas})", list(pares)).fetchone()[0]


def podar_intraday(dias=30):
    """Mantém só os últimos `dias` de pontos por minuto (o histórico diário fica em cotacoes)."""
    with conexao() as con:
        con.execute("DELETE FROM intraday WHERE ts < ?", (int(time.time()) - dias * 86400,))


def ultimo_intraday(par):
    """(ts, venda) da cotação mais recente gravada de um par, ou None."""
    with conexao() as con:
        return con.execute("SELECT ts, venda FROM intraday WHERE par = ? ORDER BY ts DESC LIMIT 1", (par,)).fetchone()
