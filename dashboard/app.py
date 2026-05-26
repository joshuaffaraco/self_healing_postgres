"""
dashboard/app.py
Dashboard Self-Healing PostgreSQL
"""

import streamlit as st
import sys, os, json
from datetime import datetime

try:
    from dotenv import load_dotenv
    # Tenta carregar o .env a partir de múltiplos caminhos possíveis
    _here = os.path.dirname(os.path.abspath(__file__))
    for _env_path in [
        os.path.join(_here, "..", ".env"),        # dashboard/../.env  (padrão)
        os.path.join(_here, ".env"),              # dashboard/.env
        os.path.join(os.getcwd(), ".env"),        # diretório atual
    ]:
        if os.path.exists(_env_path):
            load_dotenv(_env_path, override=True)
            break
except ImportError:
    pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

st.set_page_config(page_title="Self-Healing PostgreSQL", page_icon="🛡️", layout="wide")

try:
    from storage.database import (
        init_db, listar_erros, buscar_solucoes_por_erro,
        buscar_erro_por_id, estatisticas, salvar_erro,
        salvar_solucoes, marcar_solucao_aplicada, marcar_erro_resolvido,
    )
    from agent.diagnostico import capturar_erro_simulado, coletar_contexto, get_pg_connection
    from agent.gemini_analyzer import analisar_erro, analisar_erro_modo_demo, QuotaExcedidaError
except Exception as e:
    st.error(f"Erro ao importar módulos: {e}")
    st.stop()

# ── CSS ───────────────────────────────────────────────────────────────────────
st.markdown("""<style>
    html, body, [class*="css"] { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }
    .stApp { background-color: #0d1117; }
    .block-container { padding: 1.5rem 2rem 2rem !important; max-width: 1400px; }
    [data-testid="stSidebar"] { background-color: #161b22 !important; border-right: 1px solid #30363d; }
    .stButton > button {
        background-color: #21262d !important; color: #f0f6fc !important;
        border: 1px solid #30363d !important; border-radius: 6px !important; font-size: 0.83rem !important;
    }
    .stButton > button:hover { background-color: #30363d !important; border-color: #8b949e !important; }
    .stTabs [data-baseweb="tab-list"] { background-color: #161b22; border-bottom: 1px solid #30363d; }
    .stTabs [data-baseweb="tab"] { background-color: transparent !important; color: #8b949e !important; }
    .stTabs [aria-selected="true"] { background-color: #0d1117 !important; color: #f0f6fc !important; border-bottom: 2px solid #1f6feb !important; }
    .stTabs [aria-selected="false"] { border-bottom: 2px solid transparent !important; }
    .stTabs [data-baseweb="tab-highlight"] { background-color: #1f6feb !important; }
    .stTabs [data-baseweb="tab-border"] { background-color: #30363d !important; }
    .stTabs [data-baseweb="tab-panel"] { background-color: #0d1117; padding-top: 1rem; }
    .stSelectbox > div > div { background-color: #21262d !important; border-color: #30363d !important; color: #f0f6fc !important; }
    .stTextInput input { background-color: #21262d !important; border-color: #30363d !important; color: #f0f6fc !important; }
    .streamlit-expanderHeader { background-color: #161b22 !important; border: 1px solid #30363d !important; border-radius: 6px !important; color: #f0f6fc !important; }
    .streamlit-expanderContent { background-color: #161b22 !important; border: 1px solid #30363d !important; border-top: none !important; }
    .card { background-color: #161b22; border: 1px solid #30363d; border-radius: 10px; padding: 1.2rem 1.4rem; margin-bottom: 0.8rem; }
    .sec-title { font-size: 0.68rem; font-weight: 600; color: #484f58; text-transform: uppercase; letter-spacing: 0.1em; padding-bottom: 0.5rem; border-bottom: 1px solid #21262d; margin-bottom: 0.8rem; }
    .badge { display: inline-block; padding: 2px 9px; border-radius: 20px; font-size: 0.7rem; font-weight: 600; }
    .badge-baixo   { background:#1a3622; color:#3fb950; border:1px solid #238636; }
    .badge-medio   { background:#2d2208; color:#e3b341; border:1px solid #9e6a03; }
    .badge-alto    { background:#3d1c1c; color:#f85149; border:1px solid #da3633; }
    .badge-critico { background:#4a0a0a; color:#ff6e6e; border:1px solid #b91c1c; }
    .badge-info    { background:#112030; color:#79c0ff; border:1px solid #1f6feb; }
    /* Dialog */
    [data-testid="stModal"] > div { background-color: #161b22 !important; border: 1px solid #30363d !important; }
</style>""", unsafe_allow_html=True)

init_db()

# ── Session State ─────────────────────────────────────────────────────────────
for k, v in {
    "erro_selecionado_id": None,
    "modo_api": "demo",
    "tipo_grafico_clicado": None,
    "abrir_modal": False,
    "risco_grafico_clicado": None,
    "abrir_modal_risco": False,
    "tab_ativa": "dashboard",
}.items():
    if k not in st.session_state:
        st.session_state[k] = v

# ── Helpers ───────────────────────────────────────────────────────────────────
def badge_risco(nivel):
    mapa = {"baixo":"badge-baixo","médio":"badge-medio","medio":"badge-medio",
            "alto":"badge-alto","crítica":"badge-critico","critica":"badge-critico","crítico":"badge-critico"}
    cls = mapa.get((nivel or "").lower(), "badge-info")
    return f'<span class="badge {cls}">{(nivel or "N/A").upper()}</span>'

def badge_status(resolvido):
    return '<span class="badge badge-baixo">RESOLVIDO</span>' if resolvido else '<span class="badge badge-medio">PENDENTE</span>'

def fmt_data(dt_str):
    try:
        return datetime.fromisoformat(dt_str).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return dt_str or "-"

def _norm(n):
    return (n or "").lower().replace("é","e").replace("í","i").replace("ú","u") \
        .replace("ã","a").replace("â","a").replace("ê","e").replace("ô","o").replace("ó","o").replace("á","a")

def _detectar_anomalias(ctx: dict) -> list:
    """
    Analisa o contexto coletado do PostgreSQL e retorna uma lista de
    anomalias reais detectadas para enviar ao Gemini.
    Cada item: {"tipo_erro", "codigo_erro", "mensagem"}
    """
    anomalias = []
    BLOAT_THRESHOLD = float(os.environ.get("BLOAT_THRESHOLD_PCT", "20"))
    SLOW_MS         = int(os.environ.get("SLOW_QUERY_THRESHOLD_MS", "5000"))

    # 1. Table Bloat — tabelas com alto percentual de dead tuples
    for t in ctx.get("bloat_tabelas", []):
        pct = float(t.get("pct_dead") or 0)
        if pct >= BLOAT_THRESHOLD:
            anomalias.append({
                "tipo_erro":   "Table Bloat",
                "codigo_erro": "PG-BLOAT-001",
                "mensagem": (
                    f"Tabela '{t['tabela']}' possui {pct:.1f}% de dead tuples "
                    f"({t.get('dead_tuples', '?')} mortas / {t.get('live_tuples', '?')} vivas). "
                    f"Último autovacuum: {t.get('last_autovacuum') or 'nunca'}."
                ),
            })

    # 2. FK sem índice
    fk_sem_idx = ctx.get("fk_sem_indice", [])
    if fk_sem_idx:
        detalhes = "; ".join(
            f"{r['tabela']}.{r['coluna']} ({r['constraint_fk']})"
            for r in fk_sem_idx[:5]
        )
        anomalias.append({
            "tipo_erro":   "Missing Index",
            "codigo_erro": "PG-IDX-001",
            "mensagem": (
                f"{len(fk_sem_idx)} Foreign Key(s) sem índice detectada(s): {detalhes}. "
                "JOINs nestas colunas resultam em Sequential Scans."
            ),
        })

    # 3. Conexões próximas do limite
    conexoes = ctx.get("conexoes", [])
    total_conn = sum(int(c.get("total", 0)) for c in conexoes)
    if total_conn >= 80:
        estados = ", ".join(f"{c['state']}={c['total']}" for c in conexoes)
        anomalias.append({
            "tipo_erro":   "Connection Limit",
            "codigo_erro": "53300",
            "mensagem": (
                f"Total de {total_conn} conexões ativas/idle detectadas ({estados}). "
                "O banco pode estar próximo do limite max_connections."
            ),
        })

    # 4. Locks ativos (deadlock em potencial)
    locks = ctx.get("locks_ativos", [])
    if locks:
        queries = "; ".join(str(l.get("query_resumo",""))[:80] for l in locks[:3])
        anomalias.append({
            "tipo_erro":   "Deadlock",
            "codigo_erro": "40P01",
            "mensagem": (
                f"{len(locks)} processo(s) aguardando Lock no banco. "
                f"Queries bloqueadas: {queries}."
            ),
        })

    # 5. Queries lentas
    lentas = [q for q in ctx.get("queries_lentas", [])
              if int(q.get("media_ms") or 0) >= SLOW_MS]
    if lentas:
        top = lentas[0]
        anomalias.append({
            "tipo_erro":   "Slow Query",
            "codigo_erro": "PG-PERF-001",
            "mensagem": (
                f"{len(lentas)} query(ies) com tempo médio acima de {SLOW_MS}ms. "
                f"Pior caso: {top.get('media_ms')}ms — "
                f"{str(top.get('query',''))[:120]}."
            ),
        })

    # 6. Cache hit ratio baixo
    cache = ctx.get("cache_hit_ratio", {})
    ratio = float(cache.get("cache_hit_ratio_pct") or 100)
    if ratio < 95 and (int(cache.get("hits") or 0) + int(cache.get("reads") or 0)) > 1000:
        anomalias.append({
            "tipo_erro":   "Low Cache Hit Ratio",
            "codigo_erro": "PG-CACHE-001",
            "mensagem": (
                f"Cache hit ratio em {ratio:.1f}% (ideal ≥ 95%). "
                f"hits={cache.get('hits')}, reads={cache.get('reads')}. "
                "O banco está realizando muitas leituras em disco."
            ),
        })

    # 7. Tabelas com vacuum necessário mas autovacuum pendente há muito tempo
    vac = ctx.get("vacuum_necessario", [])
    if vac:
        nomes = ", ".join(str(v.get("tabela","")) for v in vac[:3])
        anomalias.append({
            "tipo_erro":   "Autovacuum Disabled",
            "codigo_erro": "PG-VAC-001",
            "mensagem": (
                f"{len(vac)} tabela(s) acima do threshold de vacuum sem execução: {nomes}. "
                "Autovacuum pode estar desabilitado ou sobrecarregado."
            ),
        })

    return anomalias


TIPOS_ERRO = {
    "bloat":                   "Table Bloat - Dead tuples excessivos",
    "indice_ausente":          "Missing Index - FK sem indice",
    "conexoes_esgotadas":      "Connection Limit - Conexoes esgotadas",
    "deadlock":                "Deadlock - Transacoes em ciclo",
    "query_lenta":             "Slow Query - Performance degradada",
    "cache_baixo":             "Low Cache Hit Ratio - Cache insuficiente",
    "autovacuum_desabilitado": "Autovacuum Disabled - Vacuum desativado",
    "indice_invalido":         "Invalid Index - Indice corrompido",
    "replicacao_atrasada":     "Replication Lag - Replica atrasada",
    "sequencia_esgotada":      "Sequence Overflow - Sequence no limite",
}

# ── Dialog (DEVE ser definido antes de qualquer st.* de layout) ───────────────
# REGRA DO STREAMLIT: @st.dialog só funciona se chamado no escopo RAIZ da página,
# nunca dentro de with tab:, with col:, with expander: etc.
@st.dialog("Erros do tipo selecionado", width="large")
def modal_tipo(tipo_erro):
    todos = listar_erros()
    erros_tipo = [e for e in todos if e["tipo_erro"] == tipo_erro]

    st.markdown(
        f'<div style="font-size:0.75rem;color:#8b949e;margin-bottom:1rem;">'
        f'<strong style="color:#f0f6fc;">{len(erros_tipo)}</strong> registro(s) para '
        f'<strong style="color:#58a6ff;">{tipo_erro}</strong></div>',
        unsafe_allow_html=True,
    )

    if not erros_tipo:
        st.info("Nenhum erro deste tipo registrado.")
        return

    for e in erros_tipo:
        resolvido  = int(e["resolvido"] or 0)
        tag_status = ' &nbsp;<span class="badge badge-baixo">RESOLVIDO</span>' if resolvido else ""
        borda      = "#238636" if resolvido else "#30363d"
        msg        = (e["mensagem"] or "")[:120] + ("..." if len(e["mensagem"] or "") > 120 else "")

        st.markdown(f"""
        <div style="background:#0d1117;border:1px solid {borda};border-radius:8px;
                    padding:0.9rem 1.1rem 0.8rem;margin-bottom:0.6rem;">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">
                <div style="font-size:0.88rem;font-weight:600;color:#f0f6fc;">#{e['id']} — {e['tipo_erro']}</div>
                <div>{badge_risco(e['nivel_risco'])}{tag_status}</div>
            </div>
            <div style="font-size:0.78rem;color:#8b949e;margin-top:0.4rem;line-height:1.6;">{msg}</div>
            <div style="font-size:0.67rem;color:#484f58;margin-top:0.2rem;">
                {fmt_data(e['criado_em'])} &middot; {e['qtd_solucoes']} solucoes
            </div>
        </div>""", unsafe_allow_html=True)

@st.dialog("Erros por nível de risco", width="large")
def modal_risco(nivel_risco):
    todos = listar_erros()
    # Filtra normalizando acentos para bater com qualquer variante
    erros_risco = [e for e in todos if _norm(e["nivel_risco"]) == _norm(nivel_risco.lower())]

    st.markdown(
        f'<div style="font-size:0.75rem;color:#8b949e;margin-bottom:1rem;">'
        f'<strong style="color:#f0f6fc;">{len(erros_risco)}</strong> registro(s) com risco '
        f'<strong style="color:#58a6ff;">{nivel_risco.upper()}</strong> '
        f'<span style="color:#484f58;">(incluindo resolvidos)</span></div>',
        unsafe_allow_html=True,
    )

    if not erros_risco:
        st.info("Nenhum erro com este nível de risco registrado.")
        return

    for e in erros_risco:
        resolvido  = int(e["resolvido"] or 0)
        tag_status = ' &nbsp;<span class="badge badge-baixo">RESOLVIDO</span>' if resolvido else ""
        borda      = "#238636" if resolvido else "#30363d"
        msg        = (e["mensagem"] or "")[:120] + ("..." if len(e["mensagem"] or "") > 120 else "")

        st.markdown(f"""
        <div style="background:#0d1117;border:1px solid {borda};border-radius:8px;
                    padding:0.9rem 1.1rem 0.8rem;margin-bottom:0.6rem;">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">
                <div style="font-size:0.88rem;font-weight:600;color:#f0f6fc;">#{e['id']} — {e['tipo_erro']}</div>
                <div>{badge_risco(e['nivel_risco'])}{tag_status}</div>
            </div>
            <div style="font-size:0.78rem;color:#8b949e;margin-top:0.4rem;line-height:1.6;">{msg}</div>
            <div style="font-size:0.67rem;color:#484f58;margin-top:0.2rem;">
                {fmt_data(e['criado_em'])} &middot; {e['qtd_solucoes']} solucoes
            </div>
        </div>""", unsafe_allow_html=True)

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### 🛡️ Self-Healing PG")
    st.caption("PostgreSQL Assistant v1.0")
    st.divider()
    st.markdown("**Modo de Análise**")
    modo = st.radio("modo", ["🎭 Demo (offline)", "🤖 Gemini API (gratuito)"],
                    index=0 if st.session_state.modo_api == "demo" else 1,
                    label_visibility="collapsed")
    st.session_state.modo_api = "demo" if "Demo" in modo else "gemini"
    if st.session_state.modo_api == "gemini":
        key_ok = bool(os.environ.get("GEMINI_API_KEY", "").strip())
        if key_ok:
            chave = os.environ["GEMINI_API_KEY"]
            st.success("API Key configurada ✓")
            if st.button("🔌 Testar Conexão", width="stretch"):
                with st.spinner("Testando modelos disponíveis..."):
                    import urllib.request as _ur, urllib.error as _ue, json as _json
                    MODELOS_TESTE = [
                        "gemini-2.5-flash-lite",   # 15 RPM · 1.000 RPD
                        "gemini-2.5-flash",         # 10 RPM ·   250 RPD
                        "gemini-2.5-pro",           #  5 RPM ·   100 RPD
                    ]
                    BASE = "https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={k}"
                    body = _json.dumps({
                        "contents": [{"parts": [{"text": "Responda apenas: OK"}]}],
                        "generationConfig": {"maxOutputTokens": 5},
                    }).encode("utf-8")

                    funcionou = False
                    quota_esgotada = False
                    for _modelo in MODELOS_TESTE:
                        try:
                            req = _ur.Request(
                                BASE.format(m=_modelo, k=chave), data=body,
                                headers={"Content-Type": "application/json"},
                                method="POST"
                            )
                            with _ur.urlopen(req, timeout=10) as r:
                                resp = _json.loads(r.read().decode("utf-8"))
                            resposta = resp["candidates"][0]["content"]["parts"][0]["text"].strip()
                            st.success(f"Conexão OK ✓  Modelo: `{_modelo}`  Resposta: '{resposta}'")
                            funcionou = True
                            break
                        except _ue.HTTPError as e:
                            corpo = e.read().decode("utf-8")
                            try:
                                msg = _json.loads(corpo)["error"]["message"][:120]
                            except Exception:
                                msg = corpo[:120]
                            if e.code == 429:
                                quota_esgotada = True
                                st.warning(f"⚠️ `{_modelo}`: quota esgotada (429)")
                            else:
                                st.warning(f"❌ `{_modelo}`: HTTP {e.code} — {msg}")
                        except _ue.URLError as e:
                            st.error(f"Sem conexão com a internet: {e.reason}")
                            break
                        except Exception as e:
                            st.warning(f"❌ `{_modelo}`: {e}")
                    if not funcionou:
                        if quota_esgotada:
                            st.warning(
                                "⚠️ **Quota esgotada** em todos os modelos — a chave está válida, "
                                "mas o limite gratuito foi atingido.\n\n"
                                "**O sistema funcionará normalmente usando o modo Demo** até a quota ser renovada (resetada a cada minuto/dia).\n\n"
                                "Para mais quota: crie um novo projeto em aistudio.google.com/app/apikey"
                            )
                        else:
                            st.error("Nenhum modelo disponível com esta chave. Crie uma nova chave em aistudio.google.com/app/apikey")
        else:
            st.error("GEMINI_API_KEY não encontrada no .env")
            st.caption("Adicione ao .env:\nGEMINI_API_KEY=AIzaSy...")
    st.divider()

    # ── Modo DEMO: mantém seletor de tipo + botão simular ─────────────────────
    if st.session_state.modo_api == "demo":
        st.markdown("**Simular Novo Erro**")
        tipo_sel = st.selectbox("Tipo", list(TIPOS_ERRO.keys()),
                                format_func=lambda k: TIPOS_ERRO[k],
                                label_visibility="collapsed")
        if st.button("⚡ Diagnosticar Erro", width="stretch"):
            with st.spinner("Analisando..."):
                try:
                    raw = capturar_erro_simulado(tipo_sel)
                    res = analisar_erro_modo_demo(raw["tipo_erro"], raw["mensagem"])

                    if not res.get("solucoes"):
                        st.error("Nenhuma solução retornada. Tente novamente.")
                    else:
                        eid = salvar_erro(tipo_erro=raw["tipo_erro"], mensagem=raw["mensagem"],
                                          codigo_erro=raw.get("codigo_erro",""),
                                          contexto=raw.get("contexto",{}), fonte="simulado")
                        salvar_solucoes(eid, res["solucoes"], res,
                                        res.get("_meta",{}).get("modelo",""),
                                        res.get("_meta",{}).get("tokens_usados",0))
                        st.session_state.erro_selecionado_id = eid
                        st.session_state.tab_ativa = "erros"
                        st.session_state.pop("ultimo_fallback_motivo", None)
                        st.success(f"Diagnóstico #{eid} gerado! [demo]")
                        st.rerun()
                except Exception as ex:
                    st.error(f"Erro inesperado: {ex}")

    # ── Modo GEMINI: analisa o banco de dados real ────────────────────────────
    else:
        st.markdown("**Analisar Banco de Dados**")
        pg_dsn = os.environ.get("PG_DSN", "").strip()
        if not pg_dsn:
            st.error("PG_DSN não encontrada no .env")
            st.caption("Adicione ao .env:\nPG_DSN=host=localhost port=5432 dbname=... user=... password=...")
        else:
            # Mostra qual banco será analisado
            _db_preview = pg_dsn.split("dbname=")[-1].split()[0] if "dbname=" in pg_dsn else pg_dsn[:30]
            st.caption(f"🗄️ Banco: `{_db_preview}`")

        if st.button("🔬 Iniciar Análise do Banco", width="stretch",
                     disabled=not pg_dsn):
            if not os.environ.get("GEMINI_API_KEY", "").strip():
                st.error("GEMINI_API_KEY não encontrada. Verifique o .env.")
            else:
                with st.spinner("Conectando ao PostgreSQL e coletando métricas..."):
                    try:
                        conn = get_pg_connection(pg_dsn)
                        ctx  = coletar_contexto(conn)
                        conn.close()
                    except Exception as ex:
                        st.error(f"Falha ao conectar ao PostgreSQL:\n\n{ex}")
                        ctx = None

                if ctx:
                    # ── Detecta anomalias reais no contexto coletado ──────────
                    anomalias = _detectar_anomalias(ctx)

                    if not anomalias:
                        st.success("✅ Nenhuma anomalia crítica detectada no banco agora.")
                    else:
                        st.info(f"🔍 {len(anomalias)} anomalia(s) detectada(s) — enviando ao Gemini...")
                        _status = st.empty()
                        _log    = st.container()
                        salvos = 0
                        erros_salvos = []
                        for i, ano in enumerate(anomalias, 1):
                            _status.caption(f"⏳ Analisando {i}/{len(anomalias)}: **{ano['tipo_erro']}**")
                            try:
                                res = analisar_erro(
                                    ano["tipo_erro"], ano["mensagem"],
                                    ano.get("codigo_erro",""), ctx,
                                )
                                is_fallback = res.get("_meta",{}).get("fallback_demo", False)
                                if is_fallback:
                                    st.session_state["ultimo_fallback_motivo"] =                                         res["_meta"].get("fallback_motivo","")
                                    _status.empty()
                                    st.warning(
                                        "**Quota Gemini esgotada** — resultado pré-fabricado, "
                                        "nenhum registro foi salvo.",
                                        icon="⚠️",
                                    )
                                    break
                                if res.get("solucoes"):
                                    eid = salvar_erro(
                                        tipo_erro=ano["tipo_erro"],
                                        mensagem=ano["mensagem"],
                                        codigo_erro=ano.get("codigo_erro",""),
                                        contexto=ctx,
                                        fonte="automatico",
                                    )
                                    salvar_solucoes(eid, res["solucoes"], res,
                                                    res.get("_meta",{}).get("modelo",""),
                                                    res.get("_meta",{}).get("tokens_usados",0))
                                    erros_salvos.append(eid)
                                    salvos += 1
                                    _log.success(
                                        f"✅ **#{eid} — {ano['tipo_erro']}** inserido em "
                                        f"Erros e Soluções com {len(res['solucoes'])} solução(ões)."
                                    )
                            except QuotaExcedidaError as ex:
                                _status.empty()
                                st.warning(f"⚠️ Quota Gemini esgotada durante análise.\n\n{ex}")
                                break
                            except RuntimeError as ex:
                                _status.empty()
                                st.error(f"Falha na API Gemini:\n\n{ex}")
                                break

                        _status.empty()
                        if salvos:
                            st.session_state.pop("ultimo_fallback_motivo", None)
                            st.session_state.erro_selecionado_id = erros_salvos[-1]
                            st.session_state.tab_ativa = "erros"
                            modelo = res.get("_meta",{}).get("modelo","?")
                            st.success(f"✔ {salvos} diagnóstico(s) salvo(s) em Erros e Soluções! [{modelo}]")
                            st.rerun()

    st.divider()
    st.caption("PFC - Self-Healing em Bancos de Dados Relacionais")

# ── Cabeçalho ─────────────────────────────────────────────────────────────────
st.markdown("""<div class="card" style="border-top:3px solid #1f6feb;margin-bottom:1.5rem;">
    <h2 style="margin:0;color:#f0f6fc;font-size:1.4rem;">🛡️ Self-Healing PostgreSQL Dashboard</h2>
    <p style="margin:4px 0 0;color:#8b949e;font-size:0.82rem;">PFC · Diagnóstico Autônomo & Correção Assistida por IA · Google Gemini (gratuito)</p>
</div>""", unsafe_allow_html=True)

# ── Banner de fallback (exibido enquanto quota estiver esgotada) ──────────────
if st.session_state.get("ultimo_fallback_motivo"):
    st.warning(
        "**Último diagnóstico usou modo Demo** (quota Gemini esgotada). "
        "Os resultados são pré-fabricados. Aguarde alguns minutos e tente novamente, "
        "ou crie um novo projeto em [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey) "
        "para obter uma nova cota.",
        icon="⚠️",
    )

# ── Tabs ──────────────────────────────────────────────────────────────────────
# tab_ativa controla qual aba abre. Mapeamos para índice numérico para o
# argumento default_active_tab (disponível a partir do Streamlit 1.35).
# Se a versão for mais antiga, caímos no fallback sem erro.
_TAB_INDEX = {"dashboard": 0, "erros": 1, "sobre": 2}
_tab_idx   = _TAB_INDEX.get(st.session_state.tab_ativa, 0)

try:
    tab_dash, tab_erros, tab_sobre = st.tabs(
        ["📊 Dashboard", "🔍 Erros e Soluções", "ℹ️ Sobre"],
        default_active_tab=_tab_idx,
    )
except TypeError:
    # Versão do Streamlit não suporta default_active_tab — usa tabs normais
    tab_dash, tab_erros, tab_sobre = st.tabs(["📊 Dashboard", "🔍 Erros e Soluções", "ℹ️ Sobre"])

# Reseta para dashboard após usar, para não travar na aba erros para sempre
st.session_state.tab_ativa = "dashboard"

# ════════════════════════════════════════════════════════════════════
# TAB 1 — DASHBOARD
# ════════════════════════════════════════════════════════════════════
with tab_dash:
    try:
        stats = estatisticas()
    except Exception as e:
        st.error(f"Erro: {e}")
        stats = {"total":0,"resolvidos":0,"pendentes":0,"por_tipo":[],"por_risco":[],"por_dia":[]}

    taxa = round(100 * stats["resolvidos"] / max(stats["total"], 1))
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(f'<div class="card" style="border-bottom:3px solid #1f6feb;text-align:center;"><div style="font-size:2rem;font-weight:700;color:#f0f6fc;">{stats["total"]}</div><div style="font-size:0.72rem;color:#8b949e;text-transform:uppercase;">Total de Erros</div></div>', unsafe_allow_html=True)
    with c2:
        st.markdown(f'<div class="card" style="border-bottom:3px solid #e3b341;text-align:center;"><div style="font-size:2rem;font-weight:700;color:#f0f6fc;">{stats["pendentes"]}</div><div style="font-size:0.72rem;color:#8b949e;text-transform:uppercase;">Pendentes</div></div>', unsafe_allow_html=True)
    with c3:
        st.markdown(f'<div class="card" style="border-bottom:3px solid #238636;text-align:center;"><div style="font-size:2rem;font-weight:700;color:#f0f6fc;">{stats["resolvidos"]}</div><div style="font-size:0.72rem;color:#8b949e;text-transform:uppercase;">Resolvidos</div></div>', unsafe_allow_html=True)
    with c4:
        st.markdown(f'<div class="card" style="border-bottom:3px solid #8b5cf6;text-align:center;"><div style="font-size:2rem;font-weight:700;color:#f0f6fc;">{taxa}%</div><div style="font-size:0.72rem;color:#8b949e;text-transform:uppercase;">Taxa de Resolução</div></div>', unsafe_allow_html=True)

    st.markdown("")

    try:
        import plotly.express as px
        import plotly.graph_objects as go
        import pandas as pd

        L = dict(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                 font_color="#8b949e", margin=dict(l=0,r=0,t=10,b=0))

        col_a, col_b = st.columns(2)
        with col_a:
            st.markdown('<div class="sec-title">Erros por Tipo</div>', unsafe_allow_html=True)
            if stats["por_tipo"]:
                df = pd.DataFrame(stats["por_tipo"])
                fig = px.bar(df, x="cnt", y="tipo_erro", orientation="h",
                             color="cnt", color_continuous_scale=["#1f6feb","#58a6ff"],
                             labels={"cnt":"Quantidade","tipo_erro":""})
                fig.update_layout(**L, height=280, coloraxis_showscale=False,
                                  xaxis=dict(gridcolor="#21262d"), yaxis=dict(gridcolor="rgba(0,0,0,0)"))
                fig.update_traces(hovertemplate="<b>%{y}</b><br>Quantidade: %{x}<extra></extra>")
                st.caption("💡 Clique em uma barra para ver os erros desse tipo")
                evento = st.plotly_chart(fig, on_select="rerun", selection_mode="points", key="graf_tipos")
                if evento and evento.selection and evento.selection.get("points"):
                    p  = evento.selection["points"][0]
                    tc = (p.get("y") or p.get("label") or "").strip()
                    if tc:
                        st.session_state.tipo_grafico_clicado = tc
                        st.session_state.abrir_modal = True
                        st.rerun()
            else:
                st.info("Nenhum dado ainda. Simule um erro no painel lateral.")

        with col_b:
            st.markdown('<div class="sec-title">Distribuição por Risco</div>', unsafe_allow_html=True)
            if stats["por_risco"]:
                df2 = pd.DataFrame(stats["por_risco"])
                CORES = {"baixo":"#238636","médio":"#9e6a03","medio":"#9e6a03","alto":"#da3633","desconhecido":"#484f58"}
                # Ordena: Alto → Médio → Baixo → Desconhecido
                ORDEM = {"alto":0,"médio":1,"medio":1,"baixo":2,"desconhecido":3}
                df2["_ord"] = df2["nivel_risco"].map(lambda x: ORDEM.get((x or "").lower(), 3))
                df2 = df2.sort_values("_ord", ascending=False).drop(columns="_ord").reset_index(drop=True)
                # Garante coluna normalizada para lookup de cor e para o eixo y
                df2["nivel_norm"] = df2["nivel_risco"].str.lower()
                df2["cor"] = df2["nivel_norm"].map(lambda x: CORES.get(x, "#484f58"))
                df2["label_y"] = df2["nivel_risco"].str.upper()
                fig2 = go.Figure(go.Bar(
                    x=df2["cnt"],
                    y=df2["label_y"],
                    orientation="h",
                    marker_color=df2["cor"].tolist(),
                    customdata=df2["nivel_norm"].tolist(),
                    hovertemplate="<b>%{y}</b><br>Quantidade: %{x}<extra></extra>",
                ))
                fig2.update_layout(**L, height=280,
                                   xaxis=dict(gridcolor="#21262d"),
                                   yaxis=dict(gridcolor="rgba(0,0,0,0)"))
                st.caption("💡 Clique em uma barra para ver os erros desse nível de risco")
                evento2 = st.plotly_chart(fig2, on_select="rerun", selection_mode="points", key="graf_risco")
                if evento2 and evento2.selection and evento2.selection.get("points"):
                    p2 = evento2.selection["points"][0]
                    # O eixo Y usa label_y (maiúsculo, ex: "ALTO"), então normalize para lowercase
                    rc = _norm((p2.get("y") or p2.get("label") or "").strip())
                    if rc:
                        st.session_state.risco_grafico_clicado = rc
                        st.session_state.abrir_modal_risco     = True
                        st.rerun()
            else:
                st.info("Nenhum dado ainda.")

        # ── Linha do Tempo enriquecida ───────────────────────────────────
        st.markdown(
            '''<div class="sec-title" style="margin-top:1.2rem;">
                Linha do Tempo — Últimos 30 Dias
                <span style="font-weight:400;text-transform:none;letter-spacing:0;color:#8b949e;margin-left:0.6rem;">
                    Erros diagnosticados por dia.
                </span>
            </div>''',
            unsafe_allow_html=True,
        )
        dados_dia = stats.get("por_dia_enriquecido") or []
        if dados_dia:
            df3 = pd.DataFrame(dados_dia)

            # Cores: pendentes = azul principal, resolvidos = verde
            COR_PEND = "#1f6feb"
            COR_RES  = "#238636"
            COR_LINE = "#58a6ff"

            fig3 = go.Figure()

            # Barras empilhadas — pendentes (base)
            fig3.add_trace(go.Bar(
                name="Pendentes",
                x=df3["dia"],
                y=df3["pendentes"],
                marker_color=COR_PEND,
                marker_opacity=0.85,
                customdata=df3[["tipo_dominante", "total", "pendentes", "resolvidos"]].values,
                hovertemplate=(
                    "<b>%{x}</b><br>"
                    "Tipo mais frequente: <b>%{customdata[0]}</b><br>"
                    "Total do dia: <b>%{customdata[1]}</b><br>"
                    "Pendentes: <b>%{customdata[2]}</b><br>"
                    "Resolvidos: <b>%{customdata[3]}</b>"
                    "<extra></extra>"
                ),
            ))

            # Barras empilhadas — resolvidos (topo)
            fig3.add_trace(go.Bar(
                name="Resolvidos",
                x=df3["dia"],
                y=df3["resolvidos"],
                marker_color=COR_RES,
                marker_opacity=0.85,
                customdata=df3[["tipo_dominante", "total", "pendentes", "resolvidos"]].values,
                hovertemplate=(
                    "<b>%{x}</b><br>"
                    "Tipo mais frequente: <b>%{customdata[0]}</b><br>"
                    "Total do dia: <b>%{customdata[1]}</b><br>"
                    "Pendentes: <b>%{customdata[2]}</b><br>"
                    "Resolvidos: <b>%{customdata[3]}</b>"
                    "<extra></extra>"
                ),
            ))

            # Linha de acumulado diário (total)
            fig3.add_trace(go.Scatter(
                name="Total/dia",
                x=df3["dia"],
                y=df3["total"],
                mode="lines+markers",
                line=dict(color=COR_LINE, width=2, dash="dot"),
                marker=dict(color=COR_LINE, size=6, symbol="circle"),
                hoverinfo="skip",
                yaxis="y",
            ))

            fig3.update_layout(
                **L,
                height=300,
                barmode="stack",
                legend=dict(
                    orientation="h",
                    yanchor="bottom", y=1.02,
                    xanchor="right",  x=1,
                    font=dict(size=11, color="#8b949e"),
                    bgcolor="rgba(0,0,0,0)",
                ),
                xaxis=dict(
                    gridcolor="#21262d",
                    tickformat="%d/%m",
                    tickangle=-30,
                    tickfont=dict(size=10),
                ),
                yaxis=dict(
                    gridcolor="#21262d",
                    title=dict(text="Erros", font=dict(size=10, color="#484f58")),
                    tickfont=dict(size=10),
                ),
                hovermode="x unified",
            )

            st.plotly_chart(fig3, use_container_width=True)

            # Métricas rápidas abaixo do gráfico
            dias_com_erros = len(df3)
            pico_dia  = df3.loc[df3["total"].idxmax()]
            tx_res_periodo = round(100 * df3["resolvidos"].sum() / max(df3["total"].sum(), 1))
            m1, m2, m3, m4 = st.columns(4)
            with m1:
                st.markdown(
                    f'''<div style="text-align:center;padding:0.5rem 0;">
                        <div style="font-size:1.2rem;font-weight:700;color:#58a6ff;">{dias_com_erros}</div>
                        <div style="font-size:0.65rem;color:#484f58;text-transform:uppercase;">Dias c/ ocorrências</div>
                    </div>''', unsafe_allow_html=True)
            with m2:
                st.markdown(
                    f'''<div style="text-align:center;padding:0.5rem 0;">
                        <div style="font-size:1.2rem;font-weight:700;color:#f85149;">{int(pico_dia["total"])}</div>
                        <div style="font-size:0.65rem;color:#484f58;text-transform:uppercase;">Pico ({pico_dia["dia"]})</div>
                    </div>''', unsafe_allow_html=True)
            with m3:
                st.markdown(
                    f'''<div style="text-align:center;padding:0.5rem 0;">
                        <div style="font-size:1.2rem;font-weight:700;color:#3fb950;">{tx_res_periodo}%</div>
                        <div style="font-size:0.65rem;color:#484f58;text-transform:uppercase;">Taxa resolução (período)</div>
                    </div>''', unsafe_allow_html=True)
            with m4:
                media_dia = round(df3["total"].sum() / max(dias_com_erros, 1), 1)
                st.markdown(
                    f'''<div style="text-align:center;padding:0.5rem 0;">
                        <div style="font-size:1.2rem;font-weight:700;color:#e3b341;">{media_dia}</div>
                        <div style="font-size:0.65rem;color:#484f58;text-transform:uppercase;">Média erros/dia</div>
                    </div>''', unsafe_allow_html=True)
        else:
            st.info("Nenhum dado temporal ainda. Simule erros pelo painel lateral.")

    except Exception as e:
        st.error(f"Erro nos gráficos: {e}")

# ────────────────────────────────────────────────────────────────────
# CHAMADA DO DIALOG — escopo raiz, obrigatório para @st.dialog.
# abrir_modal é True apenas no ciclo imediatamente após o clique no
# gráfico. É resetado aqui para False antes de abrir, garantindo que
# nenhum outro rerun (botões da aba Erros etc.) reabra o dialog.
# ────────────────────────────────────────────────────────────────────
if st.session_state.abrir_modal and st.session_state.tipo_grafico_clicado:
    st.session_state.abrir_modal = False
    modal_tipo(st.session_state.tipo_grafico_clicado)

if st.session_state.abrir_modal_risco and st.session_state.risco_grafico_clicado:
    st.session_state.abrir_modal_risco = False
    modal_risco(st.session_state.risco_grafico_clicado)

# ════════════════════════════════════════════════════════════════════
# TAB 2 — ERROS E SOLUÇÕES
# ════════════════════════════════════════════════════════════════════
with tab_erros:
    # Banner de orientação quando o usuário vem do dialog
    if st.session_state.erro_selecionado_id:
        st.info("💡 Selecione o erro na lista à esquerda para ver as soluções.", icon="ℹ️")

    with st.expander("🔎 Filtros", expanded=False):
        fc1, fc2 = st.columns([1, 2])
        with fc1:
            filtro_status = st.radio("Status",
                ["Todos", "Somente pendentes", "Somente resolvidos"], index=0)
        with fc2:
            filtro_risco = st.multiselect("Nível de risco",
                ["baixo", "medio", "alto", "critico"],
                default=["baixo", "medio", "alto", "critico"])

    col_lista, col_det = st.columns([2, 3])

    # ── Lista ─────────────────────────────────────────────────────
    with col_lista:
        st.markdown('<div class="sec-title">Histórico de Erros</div>', unsafe_allow_html=True)
        try:
            erros = listar_erros()
        except Exception as e:
            st.error(f"Erro: {e}")
            erros = []

        if filtro_status == "Somente pendentes":
            erros = [e for e in erros if not int(e["resolvido"] or 0)]
        elif filtro_status == "Somente resolvidos":
            erros = [e for e in erros if int(e["resolvido"] or 0)]
        if filtro_risco:
            fn = [_norm(f) for f in filtro_risco]
            erros = [e for e in erros if _norm(e["nivel_risco"]) in fn or e["nivel_risco"] == "desconhecido"]

        if not erros:
            st.info("Nenhum erro. Simule um pelo painel lateral.")
        else:
            for erro in erros:
                is_sel    = st.session_state.erro_selecionado_id == erro["id"]
                resolvido = int(erro["resolvido"] or 0)
                label     = f"#{erro['id']} — {erro['tipo_erro']}"
                msg       = (erro["mensagem"] or "")[:65] + ("..." if len(erro["mensagem"] or "") > 65 else "")
                tag_res   = ' &nbsp;<span class="badge badge-baixo">RESOLVIDO</span>' if resolvido else ""
                meta      = f"{fmt_data(erro['criado_em'])} · {badge_risco(erro['nivel_risco'])}{tag_res} · {erro['qtd_solucoes']} sol."

                if is_sel:
                    st.markdown(f"""<div style="background:#1c2128;border:1px solid #1f6feb;border-radius:6px;
                        padding:0.6rem 0.9rem;margin-bottom:6px;">
                        <div style="font-size:0.85rem;font-weight:600;color:#f0f6fc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{label}</div>
                        <div style="font-size:0.7rem;color:#484f58;margin-top:4px;line-height:1.8;">{msg}<br>{meta}</div>
                    </div>""", unsafe_allow_html=True)
                else:
                    if st.button(label, key=f"btn_{erro['id']}", width="stretch"):
                        st.session_state.erro_selecionado_id = erro["id"]
                        st.rerun()
                    st.markdown(f"""<div style="padding:0 4px 6px;font-size:0.7rem;color:#484f58;
                        border-bottom:1px solid #21262d;margin-bottom:4px;margin-top:-10px;line-height:1.8;">
                        {msg}<br>{meta}</div>""", unsafe_allow_html=True)

    # ── Detalhe ───────────────────────────────────────────────────
    with col_det:
        if not st.session_state.erro_selecionado_id:
            st.markdown("""<div style="text-align:center;padding:4rem 1rem;color:#484f58;">
                <div style="font-size:3rem;">🔍</div>
                <div style="font-size:1rem;color:#8b949e;margin-top:0.5rem;">Selecione um erro na lista</div>
                <div style="font-size:0.8rem;margin-top:0.3rem;">ou simule um novo pelo painel lateral</div>
            </div>""", unsafe_allow_html=True)
        else:
            try:
                erro     = buscar_erro_por_id(st.session_state.erro_selecionado_id)
                solucoes = buscar_solucoes_por_erro(st.session_state.erro_selecionado_id)
            except Exception as e:
                st.error(f"Erro: {e}")
                erro     = None
                solucoes = []

            if erro:
                st.markdown(f"""<div class="card" style="border-left:4px solid #1f6feb;">
                    <div style="font-size:0.65rem;color:#484f58;text-transform:uppercase;">
                        #{erro['id']} · {fmt_data(erro['criado_em'])} · {erro.get('fonte','').upper()}
                    </div>
                    <div style="font-size:1.1rem;font-weight:700;color:#f0f6fc;margin:6px 0 4px;">{erro['tipo_erro']}</div>
                    <div style="font-size:0.7rem;color:#7d8590;margin-bottom:6px;font-family:monospace;">{erro.get('codigo_erro','')}</div>
                    <div>{badge_risco(erro['nivel_risco'])} &nbsp; {badge_status(int(erro['resolvido'] or 0))}</div>
                    <div style="margin-top:0.8rem;font-size:0.82rem;color:#8b949e;line-height:1.6;
                         border-top:1px solid #30363d;padding-top:0.8rem;">{erro['mensagem']}</div>
                </div>""", unsafe_allow_html=True)

                ca, cb = st.columns(2)
                with ca:
                    if not int(erro["resolvido"] or 0):
                        if st.button("✅ Marcar como Resolvido", key="btn_res", width="stretch"):
                            marcar_erro_resolvido(erro["id"])
                            st.rerun()
                with cb:
                    if st.button("✖ Fechar seleção", key="btn_fch", width="stretch"):
                        st.session_state.erro_selecionado_id = None
                        st.rerun()

                st.markdown("")
                st.markdown('<div class="sec-title">Soluções Recomendadas pela IA</div>', unsafe_allow_html=True)

                # Aviso quando o diagnóstico foi gerado pelo modo demo por fallback
                _meta_modelo = ""
                if solucoes:
                    _meta_modelo = (solucoes[0].get("modelo_ia") or "").lower()
                if _meta_modelo == "demo_offline":
                    st.info(
                        "ℹ️ Este diagnóstico foi gerado pelo **modo Demo** (quota da API Gemini "
                        "estava esgotada no momento). As soluções são pré-fabricadas mas tecnicamente "
                        "corretas para este tipo de erro.",
                        icon="ℹ️",
                    )

                if not solucoes:
                    st.warning("Nenhuma solução registrada.")
                else:
                    for sol in solucoes:
                        nivel = sol.get("nivel_risco","")
                        icone = "🟢" if nivel=="baixo" else ("🟡" if nivel in ("médio","medio") else "🔴")
                        with st.expander(f"{icone} #{sol['rank_ordem']} — {sol['titulo']}", expanded=(sol["rank_ordem"]==1)):
                            cm1, cm2, cm3 = st.columns(3)
                            with cm1:
                                st.markdown(badge_risco(sol["nivel_risco"]), unsafe_allow_html=True)
                            with cm2:
                                rev = "Reversível" if sol["reversivel"] else "IRREVERSÍVEL"
                                cor = "badge-info" if sol["reversivel"] else "badge-alto"
                                st.markdown(f'<span class="badge {cor}">{rev}</span>', unsafe_allow_html=True)
                            with cm3:
                                st.caption(f"⏱ {sol.get('tempo_estimado','?')}")
                            st.markdown(f'<div style="font-size:0.85rem;color:#c9d1d9;line-height:1.7;margin-top:0.5rem;">{sol.get("descricao","")}</div>', unsafe_allow_html=True)
                            if sol.get("impacto"):
                                st.markdown(f"""<div style="margin-top:0.8rem;background:#0d1117;border-left:3px solid #9e6a03;
                                     padding:0.6rem 0.8rem;border-radius:0 6px 6px 0;">
                                    <div style="font-size:0.65rem;color:#484f58;text-transform:uppercase;">Impacto</div>
                                    <div style="font-size:0.8rem;color:#e3b341;margin-top:2px;">{sol['impacto']}</div>
                                </div>""", unsafe_allow_html=True)
                            if sol.get("pre_requisitos"):
                                st.markdown(f'<div style="margin-top:0.6rem;font-size:0.78rem;color:#8b949e;"><span style="color:#484f58;font-size:0.65rem;text-transform:uppercase;">Pré-requisitos: </span>{sol["pre_requisitos"]}</div>', unsafe_allow_html=True)
                            if sol.get("comandos_sql"):
                                st.markdown('<div style="margin-top:0.8rem;font-size:0.65rem;color:#484f58;text-transform:uppercase;">Comandos SQL / Shell</div>', unsafe_allow_html=True)
                                for cmd in sol["comandos_sql"]:
                                    if cmd.strip().startswith(("--","#")):
                                        st.markdown(f'<div style="font-family:monospace;font-size:0.75rem;color:#484f58;padding:1px 0;">{cmd}</div>', unsafe_allow_html=True)
                                    else:
                                        st.code(cmd, language="sql")
                            st.markdown("")
                            if not sol["aplicada"]:
                                if st.button("✅ Marcar como aplicada", key=f"apply_{sol['id']}", width="stretch"):
                                    marcar_solucao_aplicada(sol["id"])
                                    st.rerun()
                            else:
                                st.success(f"✓ Aplicada em {fmt_data(sol.get('aplicada_em',''))}")

                if erro.get("contexto_json"):
                    with st.expander("🔬 Contexto técnico do banco"):
                        try:
                            st.json(json.loads(erro["contexto_json"]))
                        except Exception:
                            st.text(erro["contexto_json"])

# ════════════════════════════════════════════════════════════════════
# TAB 3 — SOBRE
# ════════════════════════════════════════════════════════════════════
with tab_sobre:
    col1, col2 = st.columns([3, 2])
    with col1:
        st.markdown("""<div class="card" style="border-top:3px solid #1f6feb;">
            <h3 style="color:#f0f6fc;margin-top:0;">Self-Healing em Bancos de Dados Relacionais</h3>
            <p style="color:#8b949e;line-height:1.8;font-size:0.88rem;">
                Protótipo para o <strong style="color:#f0f6fc;">PFC</strong> com o tema
                <em>"Self-Healing em Bancos de Dados Relacionais: Um Protótipo de Assistente para Diagnóstico e Correção"</em>.
                Utiliza a API gratuita do <strong style="color:#1f6feb;">Google Gemini</strong> para analisar anomalias no
                PostgreSQL e gerar soluções ranqueadas por nível de risco.
            </p>
        </div>
        <div class="card">
            <h4 style="color:#f0f6fc;margin-top:0;">🏗️ Arquitetura</h4>
            <pre style="font-size:0.78rem;color:#8b949e;background:#0d1117;padding:1rem;border-radius:6px;line-height:1.9;">
PostgreSQL Local (selfhealing_db)
    psycopg2 + queries diagnósticas
agent/diagnostico.py
    contexto serializado
agent/gemini_analyzer.py  ← Google Gemini (grátis)
    JSON com soluções ranqueadas
storage/database.py  ← SQLite (histórico local)
dashboard/app.py  ← Interface Streamlit</pre>
        </div>""", unsafe_allow_html=True)
    with col2:
        st.markdown("""<div class="card">
            <h4 style="color:#f0f6fc;margin-top:0;">🛠️ Stack</h4>
            <ul style="color:#8b949e;font-size:0.85rem;line-height:2.2;padding-left:1.2rem;margin:0;">
                <li>Python 3.10+</li><li>PostgreSQL 14+</li>
                <li>Google Gemini API (gratuita)</li><li>Streamlit</li>
                <li>Plotly / Pandas</li><li>SQLite</li><li>psycopg2-binary</li>
            </ul>
        </div>
        <div class="card">
            <h4 style="color:#f0f6fc;margin-top:0;">🔍 Erros Diagnosticados</h4>
            <ul style="color:#8b949e;font-size:0.82rem;line-height:2;padding-left:1.2rem;margin:0;">
                <li>Table Bloat</li><li>Missing Index</li><li>Connection Limit</li>
                <li>Deadlock</li><li>Slow Query</li><li>Low Cache Hit Ratio</li>
                <li>Autovacuum Disabled</li><li>Invalid Index</li>
                <li>Replication Lag</li><li>Sequence Overflow</li>
            </ul>
        </div>
        <div class="card">
            <h4 style="color:#f0f6fc;margin-top:0;">📋 Como Executar</h4>
            <pre style="font-size:0.75rem;color:#8b949e;background:#0d1117;padding:0.8rem;border-radius:6px;line-height:1.8;">
pip install -r requirements.txt

psql -U postgres -c "CREATE DATABASE selfhealing_db;"
psql -U postgres -d selfhealing_db -f scripts/setup_postgres.sql

mkdir data
python -m streamlit run dashboard/app.py</pre>
        </div>""", unsafe_allow_html=True)