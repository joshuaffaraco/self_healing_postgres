"""
agent/gemini_analyzer.py
Integração com a API GRATUITA do Google Gemini (Google AI Studio)
para análise de erros PostgreSQL e geração de soluções ranqueadas.

Como obter a chave GRATUITA:
  1. Acesse: https://aistudio.google.com/app/apikey
  2. Clique em "Create API Key"
  3. Copie a chave e coloque no .env como GEMINI_API_KEY=...

Limites do plano gratuito (maio/2026 — modelos série 2.5):
  gemini-2.5-flash-lite  → 15 RPM · 1.000 req/dia  ← melhor para uso contínuo
  gemini-2.5-flash       → 10 RPM ·   250 req/dia
  gemini-2.5-pro         →  5 RPM ·   100 req/dia

  Modelos 2.0 e 1.5 foram desativados em março/2026.
  Os modelos 2.5 usam o endpoint v1beta (único suportado para essa geração).
"""

import json
import pathlib
import datetime
import decimal
import os
import re
import urllib.request
import urllib.error


class _JSONEncoder(json.JSONEncoder):
    """
    Encoder que lida com tipos extras retornados pelo psycopg2:
      - decimal.Decimal  → float
      - datetime.date / datetime.datetime → string ISO
      - bytes            → string hex
    """
    def default(self, obj):
        if isinstance(obj, decimal.Decimal):
            return float(obj)
        if isinstance(obj, (datetime.datetime, datetime.date)):
            return obj.isoformat()
        if isinstance(obj, bytes):
            return obj.hex()
        return super().default(obj)

# Modelos em ordem de preferência (free tier ativo em mai/2026).
# Flash-Lite primeiro: quota mais generosa (1.000 req/dia, 15 RPM).
# Flash e Pro como fallback para tarefas mais complexas.
MODELS = [
    "gemini-2.5-flash-lite",          # 15 RPM · 1.000 RPD — principal
    "gemini-2.5-flash",               # 10 RPM ·   250 RPD — fallback
    "gemini-2.5-pro",                 #  5 RPM ·   100 RPD — último recurso
]
MODEL = MODELS[0]

# Todos os modelos 2.5 usam v1beta (v1 retorna 404 para esta geração)
GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:generateContent?key={key}"
)


class QuotaExcedidaError(RuntimeError):
    """Lançado quando a API retorna 429 (quota esgotada)."""
    pass


def _get_api_key() -> str:
    key = os.getenv("GEMINI_API_KEY", "")
    if not key:
        raise EnvironmentError(
            "Variável GEMINI_API_KEY não definida.\n"
            "Obtenha sua chave GRATUITA em: https://aistudio.google.com/app/apikey\n"
            "Depois adicione ao arquivo .env: GEMINI_API_KEY=sua_chave_aqui"
        )
    return key


def _chamar_gemini(prompt: str) -> tuple[str, int]:
    """
    Faz uma chamada HTTP direta à API REST do Gemini.
    - 429 (quota): lança QuotaExcedidaError imediatamente (sem espera).
    - 404 (modelo indisponível): tenta o próximo modelo da lista.
    - Outros erros HTTP: lança RuntimeError.
    Retorna (texto_resposta, tokens_usados).
    """
    global MODEL
    api_key = _get_api_key()
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 4096,
            "responseMimeType": "application/json",
        },
        "safetySettings": [
            {"category": "HARM_CATEGORY_HARASSMENT",        "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH",       "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
        ],
    }
    body = json.dumps(payload).encode("utf-8")

    ultimo_erro = None
    for modelo in MODELS:
        url = GEMINI_URL.format(model=modelo, key=api_key)
        req = urllib.request.Request(
            url, data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            MODEL = modelo
            try:
                texto = data["candidates"][0]["content"]["parts"][0]["text"]
            except (KeyError, IndexError):
                raise RuntimeError(
                    f"Resposta inesperada da API Gemini: {json.dumps(data)[:300]}"
                )
            tokens = data.get("usageMetadata", {}).get("totalTokenCount", 0)
            return texto, tokens

        except urllib.error.HTTPError as e:
            error_body = e.read().decode("utf-8")

            if e.code == 429:
                # Loga e tenta o próximo modelo — não desiste no primeiro 429
                log_path = pathlib.Path(__file__).parent.parent / "data" / "erro_429.log"
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(f"\n{'='*60}\n")
                    f.write(f"[{datetime.datetime.now()}] modelo={modelo}\n")
                    f.write(f"HEADERS: {dict(e.headers)}\n")
                    f.write(f"BODY: {error_body}\n")
                ultimo_erro = f"429 no modelo '{modelo}': quota esgotada"
                continue

            if e.code == 404:
                # Modelo indisponível — tenta o próximo
                ultimo_erro = f"404 no modelo '{modelo}': {error_body[:150]}"
                continue

            # Qualquer outro erro HTTP (401, 400, 500…) → falha imediata
            raise RuntimeError(f"Erro HTTP {e.code} na API Gemini: {error_body}")

        except urllib.error.URLError as e:
            raise RuntimeError(f"Erro de conexão com a API Gemini: {e.reason}")

    # Todos os modelos falharam — verifica se foi por quota
    if ultimo_erro and "429" in ultimo_erro:
        raise QuotaExcedidaError(
            f"Quota esgotada em todos os modelos disponíveis.\n"
            f"Modelos tentados: {', '.join(MODELS)}\n"
            f"Último erro: {ultimo_erro}"
        )

    raise RuntimeError(
        f"Nenhum modelo disponível respondeu com sucesso.\n"
        f"Modelos tentados: {', '.join(MODELS)}\n"
        f"Último erro: {ultimo_erro}"
    )


def analisar_erro(
    tipo_erro: str,
    mensagem: str,
    codigo_erro: str = "",
    contexto: dict = None,
) -> dict:
    """
    Envia o erro para o Gemini e retorna diagnóstico estruturado em JSON.

    Comportamento em caso de quota esgotada (429):
      - Faz fallback SILENCIOSO para o modo Demo.
      - Nunca lança exceção por quota — o sistema sempre retorna um resultado válido.
      - O chamador pode verificar _meta["fallback_demo"] para saber se foi usado o demo.
    """
    ctx_str = json.dumps(contexto or {}, ensure_ascii=False, indent=2, cls=_JSONEncoder)

    prompt = f"""Você é um DBA sênior especialista em PostgreSQL e sistemas self-healing.

## ERRO DETECTADO

**Tipo:** {tipo_erro}
**Código:** {codigo_erro or 'N/A'}
**Mensagem:**
{mensagem}

## CONTEXTO DO BANCO DE DADOS

```json
{ctx_str}
```

## TAREFA

Analise o erro acima com base no contexto e gere um diagnóstico completo.
Retorne SOMENTE um objeto JSON válido com esta estrutura exata:

{{
  "diagnostico": "Descrição clara e técnica do problema identificado",
  "causa_raiz": "Causa raiz mais provável do problema",
  "severidade": "baixa",
  "solucoes": [
    {{
      "rank": 1,
      "titulo": "Nome curto da solução",
      "nivel_risco": "baixo",
      "descricao": "Explicação detalhada do que essa solução faz e por que resolve o problema",
      "comandos_sql": ["VACUUM ANALYZE tabela;"],
      "impacto": "O que pode acontecer ao aplicar essa solução",
      "reversivel": true,
      "tempo_estimado": "< 1 minuto",
      "pre_requisitos": "O que precisa estar garantido antes de aplicar"
    }}
  ]
}}

**Regras obrigatórias:**
1. Liste de 3 a 6 soluções, ordenadas da MAIS SEGURA (rank 1) para a MAIS ARRISCADA (rank N)
2. Rank 1 deve ter nivel_risco "baixo" — sem downtime, não-destrutiva
3. Soluções de rank alto podem ter nivel_risco "alto" (DROP, TRUNCATE, reinicialização)
4. Os comandos SQL devem ser executáveis no PostgreSQL
5. severidade deve ser: "baixa", "média", "alta" ou "crítica"
6. nivel_risco deve ser: "baixo", "médio" ou "alto"
7. Retorne JSON puro — sem markdown, sem blocos de código, sem texto fora do JSON"""

    # ── Tenta a API Gemini ────────────────────────────────────────────────────
    try:
        texto, tokens = _chamar_gemini(prompt)
        texto = texto.strip()
        texto = re.sub(r"^```(?:json)?\s*", "", texto)
        texto = re.sub(r"\s*```$", "", texto)
        resultado = json.loads(texto)
        resultado["_meta"] = {
            "modelo": MODEL,
            "tokens_usados": tokens,
            "provedor": "Google Gemini (gratuito)",
            "fallback_demo": False,
            "fallback_motivo": None,
        }
        return resultado

    # ── Quota esgotada → fallback silencioso para demo ────────────────────────
    except QuotaExcedidaError as e:
        resultado = analisar_erro_modo_demo(tipo_erro, mensagem, codigo_erro, contexto)
        resultado["_meta"].update({
            "fallback_demo": True,
            "fallback_motivo": "Quota da API Gemini esgotada (429). Resultado gerado pelo modo Demo.",
        })
        return resultado

    # ── JSON malformado → fallback também ────────────────────────────────────
    except json.JSONDecodeError:
        resultado = analisar_erro_modo_demo(tipo_erro, mensagem, codigo_erro, contexto)
        resultado["_meta"].update({
            "fallback_demo": True,
            "fallback_motivo": "Resposta da API Gemini fora do formato esperado. Resultado gerado pelo modo Demo.",
        })
        return resultado

    # ── Outros erros (conexão, chave inválida) → lança para o dashboard tratar
    except RuntimeError:
        raise


def analisar_erro_modo_demo(
    tipo_erro: str,
    mensagem: str,
    codigo_erro: str = "",
    contexto: dict = None,
) -> dict:
    """
    Modo demo/offline: retorna soluções pré-fabricadas para cada tipo de erro.
    Útil para testar o dashboard sem nenhuma chave de API ou quando a quota estiver esgotada.
    """
    solucoes_demo = {
        "Table Bloat": {
            "diagnostico": "A tabela 'pedidos' acumulou um grande número de dead tuples (linhas deletadas/atualizadas mas ainda não liberadas). O autovacuum não está sendo executado com frequência suficiente para a carga de escrita.",
            "causa_raiz": "Alto volume de UPDATE/DELETE sem execução adequada de VACUUM. O threshold do autovacuum foi atingido mas o processo não rodou no tempo esperado, possivelmente devido a uma transação longa que segurava o VACUUM.",
            "severidade": "média",
            "solucoes": [
                {
                    "rank": 1, "titulo": "VACUUM ANALYZE (online)", "nivel_risco": "baixo",
                    "descricao": "Executa VACUUM seguido de ANALYZE na tabela afetada. Completamente seguro em produção — não bloqueia leituras e escritas.",
                    "comandos_sql": ["VACUUM ANALYZE pedidos;", "SELECT n_dead_tup, n_live_tup FROM pg_stat_user_tables WHERE relname='pedidos';"],
                    "impacto": "Nenhum impacto em produção. Pode aumentar uso de CPU/IO temporariamente.",
                    "reversivel": True, "tempo_estimado": "1-5 minutos", "pre_requisitos": "Nenhum."
                },
                {
                    "rank": 2, "titulo": "Ajustar Autovacuum da tabela", "nivel_risco": "baixo",
                    "descricao": "Reduz o threshold do autovacuum especificamente para a tabela problemática, forçando execuções mais frequentes.",
                    "comandos_sql": ["ALTER TABLE pedidos SET (autovacuum_vacuum_scale_factor = 0.01, autovacuum_vacuum_threshold = 100);"],
                    "impacto": "Autovacuum rodará mais frequentemente, consumindo mais recursos em background.",
                    "reversivel": True, "tempo_estimado": "< 1 minuto", "pre_requisitos": "Nenhum."
                },
                {
                    "rank": 3, "titulo": "VACUUM FULL (offline)", "nivel_risco": "alto",
                    "descricao": "Reescreve a tabela inteira, devolvendo espaço ao SO. Requer lock exclusivo.",
                    "comandos_sql": ["-- ATENÇÃO: bloqueia a tabela completamente", "VACUUM FULL ANALYZE pedidos;"],
                    "impacto": "BLOQUEIO TOTAL da tabela durante execução. Apenas em janela de manutenção.",
                    "reversivel": False, "tempo_estimado": "5-30 minutos", "pre_requisitos": "Janela de manutenção. Backup realizado."
                },
            ]
        },
        "Missing Index": {
            "diagnostico": "Foreign keys sem índices correspondentes detectadas. O PostgreSQL realiza Sequential Scans completos ao executar JOINs, degradando performance conforme os dados crescem.",
            "causa_raiz": "O PostgreSQL cria índices para PK e UNIQUE mas NÃO para Foreign Keys. O desenvolvedor deve criá-los manualmente.",
            "severidade": "média",
            "solucoes": [
                {
                    "rank": 1, "titulo": "CREATE INDEX CONCURRENTLY", "nivel_risco": "baixo",
                    "descricao": "Cria índices sem bloquear leituras nem escritas. Ideal para produção.",
                    "comandos_sql": [
                        "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_produtos_categoria_id ON produtos(categoria_id);",
                        "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_avaliacoes_produto_id ON avaliacoes(produto_id);",
                    ],
                    "impacto": "Nenhum impacto operacional. Usa mais CPU/IO durante criação.",
                    "reversivel": True, "tempo_estimado": "1-10 minutos por índice", "pre_requisitos": "Nenhum."
                },
                {
                    "rank": 2, "titulo": "CREATE INDEX (bloqueante)", "nivel_risco": "médio",
                    "descricao": "Cria índices de forma padrão — mais rápido mas bloqueia escritas.",
                    "comandos_sql": ["CREATE INDEX IF NOT EXISTS idx_produtos_categoria_id ON produtos(categoria_id);"],
                    "impacto": "Escritas bloqueadas durante criação.",
                    "reversivel": True, "tempo_estimado": "30s - 5min", "pre_requisitos": "Janela de baixo tráfego."
                },
            ]
        },
        "Connection Limit": {
            "diagnostico": "PostgreSQL atingiu o limite máximo de conexões. Novas tentativas estão sendo recusadas com 'too many clients'.",
            "causa_raiz": "Ausência de connection pooling adequado ou vazamento de conexões na aplicação.",
            "severidade": "crítica",
            "solucoes": [
                {
                    "rank": 1, "titulo": "Terminar conexões idle ociosas", "nivel_risco": "baixo",
                    "descricao": "Encerra conexões em estado 'idle' há mais de 10 minutos.",
                    "comandos_sql": [
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state = 'idle' AND state_change < NOW() - INTERVAL '10 minutes' AND datname = current_database();"
                    ],
                    "impacto": "Conexões idle fechadas. Aplicação reconectará automaticamente.",
                    "reversivel": True, "tempo_estimado": "< 1 minuto", "pre_requisitos": "Nenhum."
                },
                {
                    "rank": 2, "titulo": "Instalar PgBouncer", "nivel_risco": "baixo",
                    "descricao": "Connection pooler que multiplexa centenas de conexões em poucas conexões reais ao PG.",
                    "comandos_sql": ["sudo apt-get install pgbouncer", "# Configurar /etc/pgbouncer/pgbouncer.ini"],
                    "impacto": "Requer mudança da porta de conexão na aplicação (6432).",
                    "reversivel": True, "tempo_estimado": "15-30 minutos", "pre_requisitos": "Acesso ao servidor."
                },
                {
                    "rank": 3, "titulo": "Aumentar max_connections", "nivel_risco": "médio",
                    "descricao": "Solução paliativa — cada conexão consome ~5-10MB de RAM.",
                    "comandos_sql": ["ALTER SYSTEM SET max_connections = 200;", "-- Requer reinício do PostgreSQL"],
                    "impacto": "Requer reinício. Maior consumo de RAM.",
                    "reversivel": True, "tempo_estimado": "2-5 minutos", "pre_requisitos": "Janela de manutenção."
                },
                {
                    "rank": 4, "titulo": "Reiniciar PostgreSQL (emergência)", "nivel_risco": "alto",
                    "descricao": "Último recurso — libera todas as conexões imediatamente.",
                    "comandos_sql": ["sudo systemctl restart postgresql"],
                    "impacto": "DOWNTIME TOTAL. Todas as transações perdidas.",
                    "reversivel": False, "tempo_estimado": "1-3 minutos", "pre_requisitos": "Autorização. Comunicação aos usuários."
                },
            ]
        },
        "Deadlock": {
            "diagnostico": "Deadlock detectado entre transações concorrentes atualizando tabelas em ordens diferentes.",
            "causa_raiz": "T1 bloqueia 'pedidos' e aguarda 'itens_pedido'; T2 fez o inverso. PostgreSQL detecta e aborta uma delas.",
            "severidade": "média",
            "solucoes": [
                {
                    "rank": 1, "titulo": "Padronizar ordem de acesso às tabelas", "nivel_risco": "baixo",
                    "descricao": "Garantir que a aplicação sempre acesse tabelas na mesma ordem previne ciclos de lock.",
                    "comandos_sql": ["SELECT pid, query, wait_event FROM pg_stat_activity WHERE wait_event_type = 'Lock';"],
                    "impacto": "Requer mudança no código da aplicação.",
                    "reversivel": True, "tempo_estimado": "Desenvolvimento: 1-4 horas", "pre_requisitos": "Acesso ao código-fonte."
                },
                {
                    "rank": 2, "titulo": "Configurar lock_timeout", "nivel_risco": "baixo",
                    "descricao": "Transações que não adquirem lock em X segundos são abortadas com erro claro.",
                    "comandos_sql": ["ALTER SYSTEM SET lock_timeout = '10s';", "SELECT pg_reload_conf();"],
                    "impacto": "Transações podem falhar rapidamente em vez de aguardar indefinidamente.",
                    "reversivel": True, "tempo_estimado": "< 1 minuto", "pre_requisitos": "Aplicação deve tratar erro com retry."
                },
            ]
        },
        "Slow Query": {
            "diagnostico": "Queries com tempo médio acima de 5 segundos identificadas, envolvendo JOINs sem índices adequados resultando em Sequential Scans.",
            "causa_raiz": "Ausência de índices compostos para os padrões de acesso mais frequentes. Estatísticas desatualizadas.",
            "severidade": "alta",
            "solucoes": [
                {
                    "rank": 1, "titulo": "Executar ANALYZE", "nivel_risco": "baixo",
                    "descricao": "Atualiza estatísticas do planner. Sem estatísticas atualizadas o PG pode escolher Sequential Scan mesmo havendo índice.",
                    "comandos_sql": ["ANALYZE pedidos, itens_pedido, produtos;"],
                    "impacto": "Nenhum impacto em produção.",
                    "reversivel": True, "tempo_estimado": "< 2 minutos", "pre_requisitos": "Nenhum."
                },
                {
                    "rank": 2, "titulo": "Criar índice composto (covering)", "nivel_risco": "baixo",
                    "descricao": "Índice cobrindo colunas de WHERE e JOIN elimina necessidade de acessar a tabela principal.",
                    "comandos_sql": [
                        "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_pedidos_cliente_status ON pedidos(cliente_id, status) INCLUDE (total, criado_em);",
                        "EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM pedidos WHERE status='pendente' ORDER BY criado_em DESC LIMIT 20;"
                    ],
                    "impacto": "Nenhum impacto operacional (CONCURRENTLY).",
                    "reversivel": True, "tempo_estimado": "2-15 minutos", "pre_requisitos": "Nenhum."
                },
                {
                    "rank": 3, "titulo": "Habilitar pg_stat_statements", "nivel_risco": "baixo",
                    "descricao": "Ativa módulo que registra estatísticas de todas as queries para identificar as N mais lentas.",
                    "comandos_sql": ["CREATE EXTENSION IF NOT EXISTS pg_stat_statements;", "SELECT query, mean_exec_time::INT FROM pg_stat_statements ORDER BY mean_exec_time DESC LIMIT 10;"],
                    "impacto": "Leve overhead de ~2-5%. Requer reinício para carregar shared_preload_libraries.",
                    "reversivel": True, "tempo_estimado": "5-10 minutos", "pre_requisitos": "Acesso ao postgresql.conf."
                },
            ]
        },
        "Low Cache Hit Ratio": {
            "diagnostico": "Cache hit ratio em 72%, abaixo do ideal de 95%+. 28% das leituras vão direto ao disco.",
            "causa_raiz": "shared_buffers subdimensionado para o volume de dados acessados.",
            "severidade": "alta",
            "solucoes": [
                {
                    "rank": 1, "titulo": "Aumentar shared_buffers", "nivel_risco": "médio",
                    "descricao": "Parâmetro mais importante para performance de leitura. Recomendado: 25% da RAM total.",
                    "comandos_sql": ["SHOW shared_buffers;", "ALTER SYSTEM SET shared_buffers = '2GB';", "ALTER SYSTEM SET effective_cache_size = '6GB';"],
                    "impacto": "Requer reinício do PostgreSQL.",
                    "reversivel": True, "tempo_estimado": "2-5 minutos", "pre_requisitos": "Verificar RAM disponível. Janela de manutenção."
                },
                {
                    "rank": 2, "titulo": "Ajustar work_mem", "nivel_risco": "baixo",
                    "descricao": "Aumentar work_mem melhora sorts e hash joins em memória.",
                    "comandos_sql": ["ALTER SYSTEM SET work_mem = '64MB';", "SELECT pg_reload_conf();"],
                    "impacto": "Maior uso de RAM por operação.",
                    "reversivel": True, "tempo_estimado": "< 1 minuto", "pre_requisitos": "max_connections × work_mem < 80% da RAM."
                },
            ]
        },
        "Autovacuum Disabled": {
            "diagnostico": "Autovacuum explicitamente desabilitado via storage parameters. Tabela acumulou dead tuples causando degradação.",
            "causa_raiz": "Decisão equivocada de desabilitar autovacuum. É essencial para o funcionamento correto do PostgreSQL.",
            "severidade": "alta",
            "solucoes": [
                {
                    "rank": 1, "titulo": "Reabilitar autovacuum", "nivel_risco": "baixo",
                    "descricao": "Remove o storage parameter e executa VACUUM imediato.",
                    "comandos_sql": ["ALTER TABLE clientes RESET (autovacuum_enabled);", "VACUUM ANALYZE clientes;"],
                    "impacto": "Nenhum. Autovacuum voltará a rodar normalmente em background.",
                    "reversivel": True, "tempo_estimado": "2-10 minutos", "pre_requisitos": "Nenhum."
                },
            ]
        },
        "Invalid Index": {
            "diagnostico": "Índices marcados como INVALID no catálogo. Ocorre quando CREATE INDEX CONCURRENTLY é interrompido.",
            "causa_raiz": "Operação interrompida por falha de conexão, crash ou cancelamento manual.",
            "severidade": "baixa",
            "solucoes": [
                {
                    "rank": 1, "titulo": "Remover e recriar índice inválido", "nivel_risco": "baixo",
                    "descricao": "Remove o índice inválido (que não está em uso) e recria com CONCURRENTLY.",
                    "comandos_sql": [
                        "SELECT indexname FROM pg_indexes pi JOIN pg_index i ON i.indexrelid = (schemaname||'.'||indexname)::regclass::oid WHERE NOT i.indisvalid;",
                        "DROP INDEX CONCURRENTLY IF EXISTS idx_produtos_nome;",
                        "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_produtos_nome ON produtos(nome);"
                    ],
                    "impacto": "Nenhum. Índice inválido não estava em uso.",
                    "reversivel": True, "tempo_estimado": "2-15 minutos", "pre_requisitos": "Nenhum."
                },
            ]
        },
        "Replication Lag": {
            "diagnostico": "Réplica de leitura com lag de mais de 4 minutos. Standby não acompanha geração de WAL do primário.",
            "causa_raiz": "Gargalo de I/O na réplica ou queries longas bloqueando aplicação do WAL (recovery conflict).",
            "severidade": "alta",
            "solucoes": [
                {
                    "rank": 1, "titulo": "Verificar recovery conflicts", "nivel_risco": "baixo",
                    "descricao": "Queries longas na réplica bloqueiam aplicação do WAL.",
                    "comandos_sql": ["SELECT pid, query, wait_event FROM pg_stat_activity WHERE wait_event_type = 'Recovery';", "ALTER SYSTEM SET max_standby_streaming_delay = '30s';", "SELECT pg_reload_conf();"],
                    "impacto": "Queries na réplica podem ser canceladas para avançar WAL.",
                    "reversivel": True, "tempo_estimado": "< 5 minutos", "pre_requisitos": "Acesso à réplica."
                },
                {
                    "rank": 2, "titulo": "Monitorar lag no primário", "nivel_risco": "baixo",
                    "descricao": "Verificar métricas de replicação em tempo real.",
                    "comandos_sql": ["SELECT client_addr, state, write_lag, flush_lag, replay_lag FROM pg_stat_replication;"],
                    "impacto": "Apenas diagnóstico.",
                    "reversivel": True, "tempo_estimado": "< 1 minuto", "pre_requisitos": "Acesso ao primário."
                },
            ]
        },
        "Sequence Overflow": {
            "diagnostico": "Sequence da PK atingiu o valor máximo do INTEGER (2.147.483.647). Novos INSERTs estão falhando.",
            "causa_raiz": "Tabela criada com SERIAL/INTEGER que suporta apenas ~2 bilhões de registros.",
            "severidade": "crítica",
            "solucoes": [
                {
                    "rank": 1, "titulo": "Migrar PK para BIGSERIAL", "nivel_risco": "alto",
                    "descricao": "Altera coluna de INTEGER para BIGINT (suporta 9.2 quintilhões de registros).",
                    "comandos_sql": [
                        "BEGIN;",
                        "ALTER TABLE pedidos ALTER COLUMN id TYPE BIGINT;",
                        "ALTER SEQUENCE pedidos_id_seq AS BIGINT;",
                        "SELECT setval('pedidos_id_seq', MAX(id)) FROM pedidos;",
                        "COMMIT;"
                    ],
                    "impacto": "LOCK exclusivo durante ALTER. Pode demorar em tabelas grandes.",
                    "reversivel": False, "tempo_estimado": "1-60 minutos", "pre_requisitos": "Backup completo. Janela de manutenção. Verificar FKs."
                },
            ]
        },
    }

    dados = solucoes_demo.get(tipo_erro)
    if not dados:
        dados = {
            "diagnostico": f"Erro do tipo '{tipo_erro}' detectado.",
            "causa_raiz": "Análise completa requer a API do Gemini (GEMINI_API_KEY).",
            "severidade": "média",
            "solucoes": [
                {
                    "rank": 1, "titulo": "Investigar logs do PostgreSQL", "nivel_risco": "baixo",
                    "descricao": "Verificar os logs detalhados para mais informações.",
                    "comandos_sql": ["tail -100 /var/log/postgresql/postgresql-$(date +%Y-%m-%d).log"],
                    "impacto": "Apenas leitura.", "reversivel": True,
                    "tempo_estimado": "< 5 minutos", "pre_requisitos": "Acesso ao servidor."
                }
            ]
        }

    dados["_meta"] = {"modelo": "demo_offline", "tokens_usados": 0, "provedor": "Demo (sem API)", "fallback_demo": False}
    return dados