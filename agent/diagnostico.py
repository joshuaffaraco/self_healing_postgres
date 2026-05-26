"""
agent/diagnostico.py
Agente de diagnóstico: conecta ao PostgreSQL, executa queries de saúde
e retorna um dicionário com o contexto completo do banco.
"""

import psycopg2
import psycopg2.extras
from typing import Optional
import os


def get_pg_connection(dsn: str = None):
    """Retorna uma conexão psycopg2. Usa DSN ou variáveis de ambiente."""
    dsn = dsn or os.getenv(
        "PG_DSN",
        "host=localhost port=5432 dbname=selfhealing_db user=postgres password=postgres",
    )
    return psycopg2.connect(dsn)


def _query_safe(conn, sql: str, defaults):
    """
    Executa uma query usando um SAVEPOINT para isolar falhas.
    Se a query falhar, faz ROLLBACK TO SAVEPOINT e retorna `defaults`
    sem contaminar a transação principal.
    """
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute("SAVEPOINT _diag")
        cur.execute(sql)
        rows = cur.fetchall()
        cur.execute("RELEASE SAVEPOINT _diag")
        cur.close()
        if isinstance(defaults, list):
            return [dict(r) for r in rows]
        # scalar / single-row
        return dict(rows[0]) if rows else defaults
    except Exception:
        try:
            cur.execute("ROLLBACK TO SAVEPOINT _diag")
            cur.execute("RELEASE SAVEPOINT _diag")
        except Exception:
            pass
        cur.close()
        return defaults


def coletar_contexto(conn) -> dict:
    """
    Executa um conjunto de queries diagnósticas no PostgreSQL e retorna
    um dicionário rico em contexto para ser enviado à IA.

    Cada query é protegida por SAVEPOINT, então uma falha isolada
    (e.g. pg_stat_statements não instalado) não aborta as demais.
    """
    # Garante que não há transação abortada pendente antes de começar
    try:
        conn.rollback()
    except Exception:
        pass

    ctx = {}

    # --- Versão e informações básicas ---
    row = _query_safe(conn, "SELECT version() AS version", {})
    ctx["versao_pg"] = row.get("version", "") if isinstance(row, dict) else ""

    # --- Tamanho total do banco ---
    row = _query_safe(
        conn,
        "SELECT pg_size_pretty(pg_database_size(current_database())) AS tamanho",
        {}
    )
    ctx["tamanho_banco"] = row.get("tamanho", "?") if isinstance(row, dict) else "?"

    # --- Conexões ativas ---
    ctx["conexoes"] = _query_safe(conn, """
        SELECT state, count(*) AS total
          FROM pg_stat_activity
         WHERE datname = current_database()
         GROUP BY state
    """, [])

    # --- Queries lentas (requer pg_stat_statements) ---
    ctx["queries_lentas"] = _query_safe(conn, """
        SELECT query, calls, total_exec_time::BIGINT AS total_ms,
               mean_exec_time::BIGINT AS media_ms, rows
          FROM pg_stat_statements
         WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
         ORDER BY mean_exec_time DESC
         LIMIT 5
    """, [])

    # --- Tabelas com maior bloat (dead tuples) ---
    ctx["bloat_tabelas"] = _query_safe(conn, """
        SELECT schemaname, relname AS tabela,
               n_dead_tup AS dead_tuples,
               n_live_tup AS live_tuples,
               last_autovacuum,
               last_autoanalyze,
               ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 2) AS pct_dead
          FROM pg_stat_user_tables
         ORDER BY n_dead_tup DESC
         LIMIT 10
    """, [])

    # --- Índices não utilizados ---
    ctx["indices_nao_usados"] = _query_safe(conn, """
        SELECT schemaname, relname AS tabela,
               indexrelname AS indice, idx_scan AS scans,
               pg_size_pretty(pg_relation_size(indexrelid)) AS tamanho
          FROM pg_stat_user_indexes
         WHERE idx_scan = 0
           AND indexrelname NOT LIKE 'pg_%'
         ORDER BY pg_relation_size(indexrelid) DESC
         LIMIT 10
    """, [])

    # --- Locks ativos ---
    ctx["locks_ativos"] = _query_safe(conn, """
        SELECT pid, usename, application_name,
               state, wait_event_type, wait_event,
               LEFT(query, 120) AS query_resumo
          FROM pg_stat_activity
         WHERE wait_event_type = 'Lock'
           AND datname = current_database()
         LIMIT 10
    """, [])

    # --- FK sem índice ---
    ctx["fk_sem_indice"] = _query_safe(conn, """
        SELECT c.conrelid::regclass AS tabela,
               a.attname AS coluna,
               c.conname AS constraint_fk
          FROM pg_constraint c
          JOIN pg_attribute a ON a.attrelid = c.conrelid
               AND a.attnum = ANY(c.conkey)
         WHERE c.contype = 'f'
           AND NOT EXISTS (
               SELECT 1 FROM pg_index i
                WHERE i.indrelid = c.conrelid
                  AND a.attnum = ANY(i.indkey)
           )
         LIMIT 20
    """, [])

    # --- Cache hit ratio ---
    ctx["cache_hit_ratio"] = _query_safe(conn, """
        SELECT
            SUM(heap_blks_hit)::BIGINT  AS hits,
            SUM(heap_blks_read)::BIGINT AS reads,
            ROUND(
                100.0 * SUM(heap_blks_hit) /
                NULLIF(SUM(heap_blks_hit) + SUM(heap_blks_read), 0), 2
            ) AS cache_hit_ratio_pct
          FROM pg_statio_user_tables
    """, {"hits": 0, "reads": 0, "cache_hit_ratio_pct": 100})

    # --- Espaço das tabelas ---
    ctx["tamanho_tabelas"] = _query_safe(conn, """
        SELECT relname AS tabela,
               pg_size_pretty(pg_total_relation_size(oid)) AS tamanho_total,
               pg_size_pretty(pg_relation_size(oid)) AS tamanho_dados,
               pg_size_pretty(pg_indexes_size(oid)) AS tamanho_indices
          FROM pg_class
         WHERE relkind = 'r'
           AND relnamespace = 'public'::regnamespace
         ORDER BY pg_total_relation_size(oid) DESC
         LIMIT 10
    """, [])

    # --- Autovacuum pendente ---
    ctx["vacuum_necessario"] = _query_safe(conn, """
        SELECT relname AS tabela,
               n_dead_tup,
               current_setting('autovacuum_vacuum_threshold')::INT +
               current_setting('autovacuum_vacuum_scale_factor')::FLOAT * reltuples AS threshold
          FROM pg_stat_user_tables
          JOIN pg_class ON pg_class.relname = pg_stat_user_tables.relname
         WHERE n_dead_tup > (
               current_setting('autovacuum_vacuum_threshold')::INT +
               current_setting('autovacuum_vacuum_scale_factor')::FLOAT * reltuples
         )
         ORDER BY n_dead_tup DESC
    """, [])

    return ctx


def testar_query(conn, sql: str) -> dict:
    """Executa EXPLAIN ANALYZE em uma query e retorna o plano."""
    cur = conn.cursor()
    try:
        cur.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) {sql}")
        plano = "\n".join(row[0] for row in cur.fetchall())
        return {"sucesso": True, "plano": plano}
    except Exception as e:
        return {"sucesso": False, "erro": str(e)}
    finally:
        cur.close()


def capturar_erro_simulado(tipo: str, conn=None) -> dict:
    """
    Simula/captura erros conhecidos do PostgreSQL para testes.
    Retorna dict com tipo_erro, codigo, mensagem e contexto.
    """
    erros_simulados = {
        "bloat": {
            "tipo_erro": "Table Bloat",
            "codigo_erro": "PG-BLOAT-001",
            "mensagem": "Tabela com alto percentual de dead tuples detectado. "
                        "A tabela 'pedidos' possui 35% de dead tuples, indicando "
                        "necessidade de VACUUM. Isso impacta performance de queries.",
        },
        "indice_ausente": {
            "tipo_erro": "Missing Index",
            "codigo_erro": "PG-IDX-001",
            "mensagem": "Foreign key sem índice detectado. A coluna 'categoria_id' "
                        "em 'produtos' referencia 'categorias(id)' mas não possui índice, "
                        "causando Sequential Scans em queries de JOIN.",
        },
        "conexoes_esgotadas": {
            "tipo_erro": "Connection Limit",
            "codigo_erro": "53300",
            "mensagem": "FATAL: sorry, too many clients already. O banco atingiu o limite "
                        "de conexões (max_connections=100). Novas conexões estão sendo recusadas.",
        },
        "deadlock": {
            "tipo_erro": "Deadlock",
            "codigo_erro": "40P01",
            "mensagem": "ERROR: deadlock detected. DETAIL: Process 1234 waits for ShareLock "
                        "on transaction 5678; blocked by process 9012. "
                        "Process 9012 waits for ShareLock on transaction 1234; blocked by process 1234.",
        },
        "query_lenta": {
            "tipo_erro": "Slow Query",
            "codigo_erro": "PG-PERF-001",
            "mensagem": "Query acima do threshold de performance (>5000ms). "
                        "SELECT com múltiplos JOINs em 'pedidos', 'itens_pedido' e 'produtos' "
                        "sem uso de índices está levando 8.3 segundos em média.",
        },
        "cache_baixo": {
            "tipo_erro": "Low Cache Hit Ratio",
            "codigo_erro": "PG-CACHE-001",
            "mensagem": "Cache hit ratio abaixo de 95% (atual: 72%). "
                        "O banco está realizando muitas operações de I/O em disco, "
                        "indicando que shared_buffers está subdimensionado para a carga atual.",
        },
        "autovacuum_desabilitado": {
            "tipo_erro": "Autovacuum Disabled",
            "codigo_erro": "PG-VAC-001",
            "mensagem": "Autovacuum foi desabilitado na tabela 'clientes' (storage_parameter). "
                        "Com 50k inserts/dia, a tabela acumulou 180k dead tuples. "
                        "Queries estão 3x mais lentas que o esperado.",
        },
        "indice_invalido": {
            "tipo_erro": "Invalid Index",
            "codigo_erro": "PG-IDX-002",
            "mensagem": "Índice 'idx_produtos_nome' está marcado como INVALID. "
                        "Uma operação de CREATE INDEX CONCURRENTLY foi interrompida. "
                        "O índice inválido ocupa 45MB e não está sendo utilizado pelo planner.",
        },
        "replicacao_atrasada": {
            "tipo_erro": "Replication Lag",
            "codigo_erro": "PG-REP-001",
            "mensagem": "Réplica de leitura com lag de 4 minutos e 32 segundos. "
                        "O standby está processando WAL mais lentamente que a geração no primário. "
                        "Queries em leitura redirecionadas ao standby podem retornar dados desatualizados.",
        },
        "sequencia_esgotada": {
            "tipo_erro": "Sequence Overflow",
            "codigo_erro": "2200H",
            "mensagem": "ERROR: nextval: reached maximum value of sequence 'pedidos_id_seq' (2147483647). "
                        "A sequence do tipo INTEGER atingiu o valor máximo. "
                        "Novos inserts na tabela 'pedidos' estão falhando.",
        },
    }

    erro = erros_simulados.get(tipo, {
        "tipo_erro": "Unknown Error",
        "codigo_erro": "PG-UNK-000",
        "mensagem": f"Erro desconhecido do tipo '{tipo}'",
    })

    # Se houver conexão real, enriquece com contexto real
    if conn:
        try:
            erro["contexto"] = coletar_contexto(conn)
        except Exception:
            erro["contexto"] = {}
    else:
        erro["contexto"] = _contexto_mock(tipo)

    return erro


def _contexto_mock(tipo: str) -> dict:
    """Contexto simulado para quando não há conexão real com o PG."""
    base = {
        "versao_pg": "PostgreSQL 16.2 on x86_64-pc-linux-gnu",
        "tamanho_banco": "142 MB",
        "conexoes": [
            {"state": "active", "total": 12},
            {"state": "idle", "total": 38},
            {"state": "idle in transaction", "total": 3},
        ],
        "cache_hit_ratio": {"hits": 198432, "reads": 8201, "cache_hit_ratio_pct": 96.03},
        "tamanho_tabelas": [
            {"tabela": "pedidos",      "tamanho_total": "28 MB",  "tamanho_dados": "18 MB",  "tamanho_indices": "10 MB"},
            {"tabela": "itens_pedido", "tamanho_total": "15 MB",  "tamanho_dados": "10 MB",  "tamanho_indices": "5 MB"},
            {"tabela": "clientes",     "tamanho_total": "8 MB",   "tamanho_dados": "5 MB",   "tamanho_indices": "3 MB"},
            {"tabela": "produtos",     "tamanho_total": "4 MB",   "tamanho_dados": "2 MB",   "tamanho_indices": "2 MB"},
            {"tabela": "pagamentos",   "tamanho_total": "3 MB",   "tamanho_dados": "2 MB",   "tamanho_indices": "1 MB"},
        ],
        "locks_ativos": [],
        "queries_lentas": [],
        "fk_sem_indice": [],
        "indices_nao_usados": [],
        "bloat_tabelas": [],
        "vacuum_necessario": [],
    }

    # Enriquece por tipo de erro
    if tipo == "bloat":
        base["bloat_tabelas"] = [
            {"tabela": "pedidos", "dead_tuples": 58230, "live_tuples": 121000, "pct_dead": 32.5,
             "last_autovacuum": "2025-01-10 03:12:00", "last_autoanalyze": "2025-01-10 03:14:00"},
            {"tabela": "itens_pedido", "dead_tuples": 12100, "live_tuples": 85000, "pct_dead": 12.5,
             "last_autovacuum": None, "last_autoanalyze": None},
        ]
    elif tipo == "indice_ausente":
        base["fk_sem_indice"] = [
            {"tabela": "produtos", "coluna": "categoria_id", "constraint_fk": "produtos_categoria_id_fkey"},
            {"tabela": "avaliacoes", "coluna": "produto_id", "constraint_fk": "avaliacoes_produto_id_fkey"},
        ]
    elif tipo == "conexoes_esgotadas":
        base["conexoes"] = [
            {"state": "active", "total": 82},
            {"state": "idle", "total": 15},
            {"state": "idle in transaction", "total": 8},
        ]
    elif tipo == "deadlock":
        base["locks_ativos"] = [
            {"pid": 1234, "usename": "app_user", "state": "active",
             "wait_event_type": "Lock", "wait_event": "relation",
             "query_resumo": "UPDATE pedidos SET status='enviado' WHERE id=42"},
            {"pid": 9012, "usename": "app_user", "state": "active",
             "wait_event_type": "Lock", "wait_event": "relation",
             "query_resumo": "UPDATE itens_pedido SET quantidade=3 WHERE pedido_id=42"},
        ]
    elif tipo == "cache_baixo":
        base["cache_hit_ratio"] = {"hits": 45000, "reads": 18000, "cache_hit_ratio_pct": 71.43}

    return base