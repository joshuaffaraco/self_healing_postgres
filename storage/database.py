"""
storage/database.py
Persistência local em SQLite para histórico de erros e soluções diagnosticadas.
"""

import sqlite3
import json
import decimal
import datetime


class _JSONEncoder(json.JSONEncoder):
    """Serializa tipos extras do psycopg2 (Decimal, date/datetime, bytes)."""
    def default(self, obj):
        if isinstance(obj, decimal.Decimal):
            return float(obj)
        if isinstance(obj, (datetime.datetime, datetime.date)):
            return obj.isoformat()
        if isinstance(obj, bytes):
            return obj.hex()
        return super().default(obj)


def _dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, cls=_JSONEncoder)
import os
from datetime import datetime
from typing import Optional

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "selfhealing.db")


def get_connection() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    """Cria as tabelas do SQLite caso não existam."""
    conn = get_connection()
    cur = conn.cursor()

    cur.executescript("""
        CREATE TABLE IF NOT EXISTS erros_diagnosticados (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            tipo_erro       TEXT NOT NULL,
            codigo_erro     TEXT,
            mensagem        TEXT NOT NULL,
            contexto_json   TEXT,
            nivel_risco     TEXT DEFAULT 'desconhecido',
            fonte           TEXT DEFAULT 'manual',
            resolvido       INTEGER DEFAULT 0,
            criado_em       TEXT NOT NULL,
            atualizado_em   TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS solucoes (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            erro_id         INTEGER NOT NULL REFERENCES erros_diagnosticados(id),
            rank_ordem      INTEGER NOT NULL,
            titulo          TEXT NOT NULL,
            nivel_risco     TEXT NOT NULL,
            descricao       TEXT,
            comandos_sql    TEXT,
            impacto         TEXT,
            reversivel      INTEGER DEFAULT 1,
            tempo_estimado  TEXT,
            aplicada        INTEGER DEFAULT 0,
            aplicada_em     TEXT,
            criado_em       TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS diagnosticos_raw (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            erro_id         INTEGER REFERENCES erros_diagnosticados(id),
            payload_json    TEXT NOT NULL,
            modelo_ia       TEXT,
            tokens_usados   INTEGER,
            criado_em       TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_erros_tipo     ON erros_diagnosticados(tipo_erro);
        CREATE INDEX IF NOT EXISTS idx_erros_criado   ON erros_diagnosticados(criado_em);
        CREATE INDEX IF NOT EXISTS idx_solucoes_erro  ON solucoes(erro_id);
    """)

    conn.commit()
    conn.close()


def salvar_erro(
    tipo_erro: str,
    mensagem: str,
    codigo_erro: str = "",
    contexto: dict = None,
    nivel_risco: str = "desconhecido",
    fonte: str = "automatico",
) -> int:
    """Insere um novo erro e retorna o ID gerado."""
    conn = get_connection()
    agora = datetime.now().isoformat()
    cur = conn.execute(
        """INSERT INTO erros_diagnosticados
               (tipo_erro, codigo_erro, mensagem, contexto_json, nivel_risco, fonte, criado_em, atualizado_em)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            tipo_erro,
            codigo_erro or "",
            mensagem,
            _dumps(contexto or {}),
            nivel_risco,
            fonte,
            agora,
            agora,
        ),
    )
    erro_id = cur.lastrowid
    conn.commit()
    conn.close()
    return erro_id


def salvar_solucoes(erro_id: int, solucoes: list, payload_raw: dict, modelo: str = "", tokens: int = 0):
    """Persiste as soluções geradas pela IA para um dado erro_id."""
    conn = get_connection()
    agora = datetime.now().isoformat()

    for sol in solucoes:
        conn.execute(
            """INSERT INTO solucoes
                   (erro_id, rank_ordem, titulo, nivel_risco, descricao,
                    comandos_sql, impacto, reversivel, tempo_estimado, criado_em)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                erro_id,
                sol.get("rank", 0),
                sol.get("titulo", ""),
                sol.get("nivel_risco", "desconhecido"),
                sol.get("descricao", ""),
                _dumps(sol.get("comandos_sql", [])),
                sol.get("impacto", ""),
                1 if sol.get("reversivel", True) else 0,
                sol.get("tempo_estimado", ""),
                agora,
            ),
        )

    conn.execute(
        """INSERT INTO diagnosticos_raw (erro_id, payload_json, modelo_ia, tokens_usados, criado_em)
           VALUES (?, ?, ?, ?, ?)""",
        (erro_id, _dumps(payload_raw), modelo, tokens, agora),
    )

    # Atualiza nível de risco do erro com base na pior solução
    # Normaliza para sem acento para evitar divergência com filtros do dashboard
    def _norm_nivel(n):
        return (n or "").lower() \
            .replace("\u00e9","e").replace("\u00ed","i").replace("\u00fa","u") \
            .replace("\u00e3","a").replace("\u00e2","a").replace("\u00ea","e") \
            .replace("\u00f3","o").replace("\u00f4","o").replace("\u00e1","a")
    niveis = [_norm_nivel(s.get("nivel_risco", "")) for s in solucoes]
    nivel_final = "alto" if "alto" in niveis else ("medio" if "medio" in niveis else "baixo")
    conn.execute(
        "UPDATE erros_diagnosticados SET nivel_risco=?, atualizado_em=? WHERE id=?",
        (nivel_final, agora, erro_id),
    )

    conn.commit()
    conn.close()


def marcar_solucao_aplicada(solucao_id: int):
    conn = get_connection()
    conn.execute(
        "UPDATE solucoes SET aplicada=1, aplicada_em=? WHERE id=?",
        (datetime.now().isoformat(), solucao_id),
    )
    conn.commit()
    conn.close()


def marcar_erro_resolvido(erro_id: int):
    conn = get_connection()
    conn.execute(
        "UPDATE erros_diagnosticados SET resolvido=1, atualizado_em=? WHERE id=?",
        (datetime.now().isoformat(), erro_id),
    )
    conn.commit()
    conn.close()


def listar_erros(limit: int = 200) -> list:
    conn = get_connection()
    rows = conn.execute(
        """SELECT e.*,
                  COUNT(s.id) AS qtd_solucoes
             FROM erros_diagnosticados e
        LEFT JOIN solucoes s ON s.erro_id = e.id
         GROUP BY e.id
         ORDER BY e.criado_em DESC
         LIMIT ?""",
        (limit,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def buscar_solucoes_por_erro(erro_id: int) -> list:
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM solucoes WHERE erro_id=? ORDER BY rank_ordem",
        (erro_id,),
    ).fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        d["comandos_sql"] = json.loads(d["comandos_sql"] or "[]")
        result.append(d)
    return result


def buscar_erro_por_id(erro_id: int) -> Optional[dict]:
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM erros_diagnosticados WHERE id=?", (erro_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def estatisticas() -> dict:
    conn = get_connection()

    total = conn.execute("SELECT COUNT(*) FROM erros_diagnosticados").fetchone()[0]
    resolvidos = conn.execute("SELECT COUNT(*) FROM erros_diagnosticados WHERE resolvido=1").fetchone()[0]
    por_tipo = conn.execute(
        "SELECT tipo_erro, COUNT(*) AS cnt FROM erros_diagnosticados GROUP BY tipo_erro ORDER BY cnt DESC"
    ).fetchall()
    por_risco = conn.execute(
        "SELECT nivel_risco, COUNT(*) AS cnt FROM erros_diagnosticados GROUP BY nivel_risco"
    ).fetchall()
    por_dia = conn.execute(
        """SELECT DATE(criado_em) AS dia, COUNT(*) AS cnt
             FROM erros_diagnosticados
            WHERE criado_em >= DATE('now', '-30 days')
            GROUP BY dia ORDER BY dia"""
    ).fetchall()

    # Timeline enriquecida: split resolvidos/pendentes + tipo dominante por dia
    por_dia_detalhe = conn.execute(
        """SELECT
               DATE(criado_em)            AS dia,
               COUNT(*)                   AS total,
               SUM(resolvido)             AS resolvidos,
               COUNT(*) - SUM(resolvido)  AS pendentes,
               nivel_risco
             FROM erros_diagnosticados
            WHERE criado_em >= DATE('now', '-30 days')
            GROUP BY dia
            ORDER BY dia"""
    ).fetchall()

    tipo_dom_rows = conn.execute(
        """SELECT DATE(e.criado_em) AS dia,
                  e.tipo_erro,
                  COUNT(*) AS cnt
             FROM erros_diagnosticados e
            WHERE e.criado_em >= DATE('now', '-30 days')
            GROUP BY dia, e.tipo_erro"""
    ).fetchall()

    conn.close()

    tipo_dom: dict = {}
    for r in tipo_dom_rows:
        d = r["dia"]
        if d not in tipo_dom or r["cnt"] > tipo_dom[d]["cnt"]:
            tipo_dom[d] = {"tipo": r["tipo_erro"], "cnt": r["cnt"]}

    por_dia_enriquecido = []
    for r in por_dia_detalhe:
        d = r["dia"]
        por_dia_enriquecido.append({
            "dia": d,
            "total": r["total"],
            "resolvidos": int(r["resolvidos"] or 0),
            "pendentes": int(r["pendentes"] or 0),
            "nivel_risco": r["nivel_risco"] or "desconhecido",
            "tipo_dominante": tipo_dom.get(d, {}).get("tipo", "—"),
        })

    return {
        "total": total,
        "resolvidos": resolvidos,
        "pendentes": total - resolvidos,
        "por_tipo": [dict(r) for r in por_tipo],
        "por_risco": [dict(r) for r in por_risco],
        "por_dia": [dict(r) for r in por_dia],
        "por_dia_enriquecido": por_dia_enriquecido,
    }