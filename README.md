# 🛡️ Self-Healing em Bancos de Dados Relacionais

> **Projeto Final de Conclusão de Curso (PFC)**  
> Tema: *"Self-Healing em Bancos de Dados Relacionais: Um Protótipo de Assistente para Diagnóstico e Correção"*

---

## 📖 Sobre o Projeto

Este projeto é um protótipo de sistema **self-healing** voltado para bancos de dados relacionais PostgreSQL. O conceito de self-healing (autocura) em sistemas computacionais refere-se à capacidade de um sistema detectar, diagnosticar e se recuperar automaticamente de falhas — sem intervenção humana direta.

O protótipo conecta-se a um banco PostgreSQL local, coleta métricas de saúde em tempo real (dead tuples, índices, locks, conexões, cache, replicação etc.) e envia essas informações para a **API do Google Gemini**, que analisa o problema e retorna um conjunto de soluções ranqueadas do nível de intervenção mais seguro ao mais crítico.

Todo o histórico de erros diagnosticados e suas respectivas soluções são persistidos localmente em **SQLite** e visualizados em um **Dashboard interativo** desenvolvido com Streamlit.

---

## 🎯 Objetivos

- Demonstrar a viabilidade de aplicar IA generativa no contexto de administração autônoma de bancos de dados
- Identificar e classificar automaticamente anomalias comuns em PostgreSQL
- Gerar soluções técnicas ranqueadas por nível de risco (baixo → médio → alto)
- Registrar e visualizar o histórico de diagnósticos em um dashboard interativo

---

## 🏗️ Arquitetura

```
┌─────────────────────────────────────────────────────────────┐
│                     PostgreSQL Local                        │
│                   (selfhealing_db)                          │
└───────────────────────────┬─────────────────────────────────┘
                            │ psycopg2 + queries diagnósticas
                            ▼
┌─────────────────────────────────────────────────────────────┐
│               agent/diagnostico.py                          │
│  Coleta: dead tuples, índices, locks, conexões,             │
│  cache hit ratio, queries lentas, replicação, sequences     │
└───────────────────────────┬─────────────────────────────────┘
                            │ contexto serializado em JSON
                            ▼
┌─────────────────────────────────────────────────────────────┐
│              agent/gemini_analyzer.py                       │
│  API Google Gemini (gratuita) — série gemini-2.5            │
│  Retorna: diagnóstico + causa raiz + soluções ranqueadas    │
└───────────────────────────┬─────────────────────────────────┘
                            │ JSON estruturado
                            ▼
┌─────────────────────────────────────────────────────────────┐
│               storage/database.py                           │
│  Persistência local em SQLite                               │
│  Histórico de erros, soluções e diagnósticos brutos         │
└───────────────────────────┬─────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│               dashboard/app.py                              │
│  Interface Streamlit com tema dark                          │
│  Gráficos interativos (Plotly), modais, filtros             │
└─────────────────────────────────────────────────────────────┘
```

---

## 🔍 Tipos de Erro Diagnosticados

| Tipo | Descrição |
|---|---|
| **Table Bloat** | Dead tuples excessivos por falta de VACUUM |
| **Missing Index** | Foreign Keys sem índice causando Sequential Scan |
| **Connection Limit** | Limite de conexões simultâneas atingido |
| **Deadlock** | Transações em ciclo de bloqueio mútuo |
| **Slow Query** | Queries com tempo de execução acima do threshold |
| **Low Cache Hit Ratio** | Cache hit abaixo de 95%, excesso de I/O em disco |
| **Autovacuum Disabled** | Autovacuum desabilitado causando acúmulo de dead tuples |
| **Invalid Index** | Índice marcado como INVALID após operação interrompida |
| **Replication Lag** | Réplica de leitura com lag excessivo em relação ao primário |
| **Sequence Overflow** | Sequence de PK atingiu o valor máximo do tipo INTEGER |

---

## 🛠️ Tecnologias Utilizadas

| Camada | Tecnologia | Função |
|---|---|---|
| **Banco de Dados** | PostgreSQL 14+ | Banco alvo do diagnóstico |
| **Linguagem** | Python 3.10+ | Back-end e agente de diagnóstico |
| **IA** | Google Gemini API (gratuita) | Análise de erros e geração de soluções |
| **Dashboard** | Streamlit 1.40+ | Interface web interativa |
| **Gráficos** | Plotly + Pandas | Visualizações e análise de dados |
| **Persistência** | SQLite | Histórico local de erros e soluções |
| **Driver PG** | psycopg2-binary | Conexão com o PostgreSQL |
| **Config** | python-dotenv | Gerenciamento de variáveis de ambiente |

---

## 📁 Estrutura do Projeto

```
self_healing_postgres/
│
├── agent/
│   ├── diagnostico.py          # Coleta métricas de saúde do PostgreSQL
│   └── gemini_analyzer.py      # Integração com a API do Google Gemini
│
├── dashboard/
│   └── app.py                  # Dashboard Streamlit (interface principal)
│
├── storage/
│   └── database.py             # Persistência SQLite — erros e soluções
│
├── scripts/
│   └── setup_postgres.sql      # Script de criação do banco de dados de exemplo
│
├── data/                       # Gerado automaticamente — banco SQLite local
│
├── .env.example                # Modelo de variáveis de ambiente
├── requirements.txt            # Dependências Python
└── README.md
```

---

## 🗄️ Banco de Dados de Exemplo

O script `scripts/setup_postgres.sql` cria um banco de dados fictício de **e-commerce** para validação e demonstração do sistema. A seguir estão as tabelas, seus campos e os dados inseridos.

### Tabelas

#### `clientes`
Armazena os dados dos clientes da loja.

| Coluna | Tipo | Descrição |
|---|---|---|
| `id` | SERIAL PK | Identificador único |
| `nome` | VARCHAR(120) | Nome completo |
| `email` | VARCHAR(180) UNIQUE | E-mail único |
| `cpf` | VARCHAR(14) UNIQUE | CPF único |
| `telefone` | VARCHAR(20) | Telefone de contato |
| `cidade` | VARCHAR(80) | Cidade do cliente |
| `estado` | CHAR(2) | UF do estado |
| `criado_em` | TIMESTAMP | Data de cadastro |
| `ativo` | BOOLEAN | Se o cliente está ativo |

**Dados inseridos:** 50 clientes de todas as regiões do Brasil.

---

#### `categorias`
Hierarquia de categorias dos produtos (suporta subcategorias via `pai_id`).

| Coluna | Tipo | Descrição |
|---|---|---|
| `id` | SERIAL PK | Identificador único |
| `nome` | VARCHAR(60) | Nome da categoria |
| `descricao` | TEXT | Descrição |
| `pai_id` | INTEGER FK | Referência à categoria pai |

**Dados inseridos:** 8 categorias — Eletrônicos, Computadores, Smartphones, Periféricos, Casa e Jardim, Esporte, Livros e Games. As categorias Computadores, Smartphones, Periféricos e Games são subcategorias de Eletrônicos.

---

#### `produtos`
Catálogo de produtos disponíveis na loja.

| Coluna | Tipo | Descrição |
|---|---|---|
| `id` | SERIAL PK | Identificador único |
| `nome` | VARCHAR(200) | Nome do produto |
| `descricao` | TEXT | Descrição detalhada |
| `preco` | NUMERIC(10,2) | Preço de venda |
| `estoque` | INTEGER | Quantidade em estoque |
| `categoria_id` | INTEGER FK | Categoria do produto |
| `sku` | VARCHAR(50) UNIQUE | Código único do produto |
| `peso_kg` | NUMERIC(6,3) | Peso em quilogramas |
| `criado_em` | TIMESTAMP | Data de cadastro |
| `ativo` | BOOLEAN | Se o produto está ativo |

**Dados inseridos:** 20 produtos, incluindo notebooks, smartphones, periféricos, consoles e livros.

> ⚠️ **Intencional para diagnóstico:** a coluna `categoria_id` **não possui índice**, o que será detectado pelo agente como *Missing Index*.

---

#### `pedidos`
Pedidos realizados pelos clientes.

| Coluna | Tipo | Descrição |
|---|---|---|
| `id` | SERIAL PK | Identificador único |
| `cliente_id` | INTEGER FK | Cliente que realizou o pedido |
| `status` | VARCHAR(30) | pendente / confirmado / enviado / entregue / cancelado |
| `total` | NUMERIC(12,2) | Valor total do pedido |
| `endereco_entrega` | TEXT | Endereço de entrega |
| `criado_em` | TIMESTAMP | Data do pedido |
| `atualizado_em` | TIMESTAMP | Última atualização |

**Dados inseridos:** 30 pedidos com datas variadas nos últimos 30 dias, distribuídos entre os diferentes status.

---

#### `itens_pedido`
Itens individuais de cada pedido.

| Coluna | Tipo | Descrição |
|---|---|---|
| `id` | SERIAL PK | Identificador único |
| `pedido_id` | INTEGER FK | Pedido ao qual pertence |
| `produto_id` | INTEGER FK | Produto do item |
| `quantidade` | INTEGER | Quantidade do produto |
| `preco_unit` | NUMERIC(10,2) | Preço unitário no momento da compra |
| `subtotal` | NUMERIC(12,2) | Calculado automaticamente (gerado) |

**Dados inseridos:** 29 itens distribuídos entre os pedidos.

---

#### `pagamentos`
Registros de pagamento associados aos pedidos.

| Coluna | Tipo | Descrição |
|---|---|---|
| `id` | SERIAL PK | Identificador único |
| `pedido_id` | INTEGER FK | Pedido correspondente |
| `metodo` | VARCHAR(30) | cartao / pix / boleto / transferencia |
| `valor` | NUMERIC(12,2) | Valor pago |
| `status` | VARCHAR(20) | pendente / aprovado / recusado / estornado |
| `transacao_id` | VARCHAR(100) | ID da transação externa |
| `pago_em` | TIMESTAMP | Data do pagamento |

**Dados inseridos:** 17 pagamentos, incluindo casos de pagamento recusado e retentativa com sucesso (pedido 21), para simular cenários reais.

---

#### `avaliacoes`
Avaliações dos produtos feitas pelos clientes após compra.

| Coluna | Tipo | Descrição |
|---|---|---|
| `id` | SERIAL PK | Identificador único |
| `produto_id` | INTEGER FK | Produto avaliado |
| `cliente_id` | INTEGER FK | Cliente que avaliou |
| `nota` | SMALLINT | Nota de 1 a 5 |
| `comentario` | TEXT | Comentário opcional |
| `criado_em` | TIMESTAMP | Data da avaliação |

**Dados inseridos:** 14 avaliações de produtos variados.

> ⚠️ **Intencional para diagnóstico:** a coluna `produto_id` **não possui índice**, o que será detectado pelo agente como *Missing Index*.

---

#### `movimentacoes_estoque`
Log de todas as entradas, saídas, ajustes e devoluções de estoque.

| Coluna | Tipo | Descrição |
|---|---|---|
| `id` | SERIAL PK | Identificador único |
| `produto_id` | INTEGER FK | Produto movimentado |
| `tipo` | VARCHAR(20) | entrada / saida / ajuste / devolucao |
| `quantidade` | INTEGER | Quantidade movimentada |
| `motivo` | TEXT | Justificativa da movimentação |
| `criado_em` | TIMESTAMP | Data da movimentação |

**Dados inseridos:** 12 movimentações cobrindo entradas iniciais, vendas, reposições, devolução e ajuste por divergência de inventário.

---

### Views

| View | Descrição |
|---|---|
| `vw_pedidos_completos` | Resumo de pedidos com dados do cliente, status de pagamento e quantidade de itens |
| `vw_estoque_critico` | Produtos com estoque abaixo de 20 unidades |

---

### Índices

Criados explicitamente no script:

| Índice | Tabela | Coluna |
|---|---|---|
| `idx_pedidos_cliente_id` | `pedidos` | `cliente_id` |
| `idx_itens_pedido_id` | `itens_pedido` | `pedido_id` |
| `idx_pagamentos_pedido_id` | `pagamentos` | `pedido_id` |

> Os índices em `produtos(categoria_id)` e `avaliacoes(produto_id)` foram **omitidos propositalmente** para que o agente de diagnóstico possa detectá-los como *Missing Index*.

---

### Resumo dos dados inseridos

| Tabela | Registros |
|---|---|
| clientes | 50 |
| categorias | 8 |
| produtos | 20 |
| pedidos | 30 |
| itens_pedido | 29 |
| pagamentos | 17 |
| avaliacoes | 14 |
| movimentacoes_estoque | 12 |

---

## ⚙️ Pré-requisitos

Antes de instalar, certifique-se de ter:

- [Python 3.10+](https://www.python.org/downloads/)
- [PostgreSQL 14+](https://www.postgresql.org/download/)
- Conta Google para obter a chave da API do Gemini

---

## 🚀 Instalação e Execução

### 1. Clonar o repositório

```bash
git clone https://github.com/seu-usuario/self-healing-postgres.git
cd self-healing-postgres
```

### 2. Instalar as dependências

```bash
pip install -r requirements.txt
```

### 3. Configurar as variáveis de ambiente

```bash
# Linux / macOS
cp .env.example .env

# Windows
copy .env.example .env
```

Abra o `.env` e preencha:

```env
# Chave gratuita — obtenha em: https://aistudio.google.com/app/apikey
GEMINI_API_KEY=AIzaSyXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX

# String de conexão com o PostgreSQL local
PG_DSN=host=localhost port=5432 dbname=selfhealing_db user=postgres password=postgres
```

### 4. Criar e popular o banco PostgreSQL

```bash
# Criar o banco
psql -U postgres -c "CREATE DATABASE selfhealing_db;"

# Executar o script de setup (tabelas + dados de exemplo)
psql -U postgres -d selfhealing_db -f scripts/setup_postgres.sql
```

### 5. Criar a pasta de dados

```bash
# Linux / macOS
mkdir data

# Windows
mkdir data
```

### 6. Iniciar o dashboard

```bash
python -m streamlit run dashboard/app.py
```

Acesse **http://localhost:8501** no navegador.

---

## 🔑 Obter a Chave da API do Gemini (gratuita)

1. Acesse [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey)
2. Faça login com sua conta Google
3. Clique em **"Create API key"** → **"Create API key in new project"**
4. Copie a chave gerada (começa com `AIzaSy...`)
5. Cole no arquivo `.env` como `GEMINI_API_KEY=...`

> **Limites gratuitos (maio/2026):**
> - `gemini-2.5-flash-lite` → 1.000 requisições/dia · 15 req/minuto *(modelo padrão)*
> - `gemini-2.5-flash` → 250 requisições/dia · 10 req/minuto *(fallback)*
> - `gemini-2.5-pro` → 100 requisições/dia · 5 req/minuto *(fallback)*

---

## 💻 Como Usar

### Modo Demo (sem API)
1. No painel lateral, selecione **🎭 Demo (offline)**
2. Escolha um tipo de erro no seletor
3. Clique em **⚡ Diagnosticar Erro**
4. Acesse a aba **Erros e Soluções** para ver o diagnóstico

### Modo Gemini API (respostas reais da IA)
1. Configure o `GEMINI_API_KEY` no `.env`
2. No painel lateral, selecione **🤖 Gemini API**
3. Clique em **🔌 Testar Conexão** para verificar se a chave está funcionando
4. Selecione um tipo de erro e clique em **⚡ Diagnosticar Erro**
5. A IA analisa o erro e retorna soluções em tempo real

---

## 📊 Funcionalidades do Dashboard

- **Dashboard** — métricas gerais (total de erros, pendentes, resolvidos, taxa de resolução), gráfico de erros por tipo (clicável com modal), distribuição por nível de risco e linha do tempo dos últimos 30 dias
- **Erros e Soluções** — lista filtrável por status e nível de risco; painel com soluções ranqueadas, comandos SQL prontos para executar e marcação de solução aplicada
- **Sobre** — descrição do projeto, arquitetura, stack e instruções de execução

---

## 📚 Referências Teóricas

- **Autonomic Computing** — IBM (2001): conceito original de sistemas auto-gerenciáveis com as propriedades de auto-configuração, auto-cura, auto-otimização e auto-proteção
- **Self-Healing Systems** — padrão arquitetural para recuperação automática de falhas sem intervenção humana
- **PostgreSQL System Catalogs** — `pg_stat_user_tables`, `pg_stat_user_indexes`, `pg_stat_activity`, `pg_locks`, `pg_stat_replication`, `pg_stat_statements`
- **LLM-Augmented DevOps** — uso de modelos de linguagem de grande escala para auxiliar em diagnóstico e operações de infraestrutura

---

## 📄 Licença

Este projeto foi desenvolvido para fins acadêmicos como Projeto Final de Conclusão de Curso. Sinta-se livre para usar como referência.