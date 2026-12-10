"""Copia o banco local (SQLite, dados/cotacao.db) para o Postgres da nuvem.

Uso (uma vez, no PC), com a URL do banco que a Vercel/Neon mostra:

    set DATABASE_URL=postgresql://usuario:senha@host/banco?sslmode=require
    python migrar_para_postgres.py

Linhas que já existem no Postgres são ignoradas: pode rodar de novo sem duplicar.
"""
import os
import sqlite3
import sys

from config import BANCO

TABELAS = {  # tabela: colunas copiadas (o id dos sinais é gerado de novo)
    "cotacoes": ["par", "ts", "data_hora", "compra", "venda", "maxima", "minima", "variacao", "origem"],
    "noticias": ["link", "titulo", "fonte", "publicada", "coletada", "pontuacao", "termos", "resumo", "pontuacao_usd"],
    "intraday": ["par", "ts", "compra", "venda"],
    "sinais": ["par", "data_hora", "cotacao", "nota", "recomendacao", "resumo"],
    "noticias_imigracao": ["link", "titulo", "fonte", "publicada", "pais", "temas", "coletada", "resumo", "imagem"],
}
LOTE = 2000


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not (os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")):
        sys.exit("Defina DATABASE_URL com a URL do Postgres antes de rodar.")
    if not BANCO.exists():
        sys.exit(f"Banco local não encontrado: {BANCO}")
    import db  # depois de conferir a variável: db.py escolhe o Postgres
    assert db.PG
    local = sqlite3.connect(BANCO)
    existentes = {r[0] for r in local.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    with db.conexao() as con:
        for tabela, cols in TABELAS.items():
            if tabela not in existentes:
                print(f"{tabela}: não existe no banco local, pulando")
                continue
            tem = {c[1] for c in local.execute(f"PRAGMA table_info({tabela})")}
            usar = [c for c in cols if c in tem]
            if tabela == "sinais":  # sem chave única: só copia se a tabela da nuvem estiver vazia
                if con.execute("SELECT COUNT(*) FROM sinais").fetchone()[0]:
                    print("sinais: já há sinais no Postgres, pulando")
                    continue
                q = f"INSERT INTO sinais ({', '.join(usar)}) VALUES ({', '.join('?' * len(usar))})"
            else:
                q = f"INSERT OR IGNORE INTO {tabela} ({', '.join(usar)}) VALUES ({', '.join('?' * len(usar))})"
            cur = local.execute(f"SELECT {', '.join(usar)} FROM {tabela}")
            total = 0
            while True:
                linhas = cur.fetchmany(LOTE)
                if not linhas:
                    break
                con.executemany(q, linhas)
                total += len(linhas)
            print(f"{tabela}: {total} linhas lidas do banco local")
    print("Pronto.")


if __name__ == "__main__":
    main()
