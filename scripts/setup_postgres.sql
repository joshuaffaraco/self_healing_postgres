-- ============================================================
-- SELF-HEALING POSTGRES - Script de Setup do Banco de Dados
-- PFC: Self-Healing em Bancos de Dados Relacionais
-- PostgreSQL 17.0 | Encoding: UTF8 | Locale: Portuguese_Brazil
-- ============================================================

-- Criar banco de dados (executar como superusuário antes deste script)
-- CREATE DATABASE selfhealing_db
--     WITH TEMPLATE = template0
--     ENCODING = 'UTF8'
--     LOCALE_PROVIDER = libc
--     LOCALE = 'Portuguese_Brazil.1252';
-- \c selfhealing_db

-- ============================================================
-- EXTENSÕES
-- ============================================================
CREATE EXTENSION IF NOT EXISTS pg_stat_statements WITH SCHEMA public;
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public;

-- ============================================================
-- TABELAS
-- ============================================================

-- Clientes
CREATE TABLE public.clientes (
    id        SERIAL,
    nome      CHARACTER VARYING(120) NOT NULL,
    email     CHARACTER VARYING(180) NOT NULL,
    cpf       CHARACTER VARYING(14),
    telefone  CHARACTER VARYING(20),
    cidade    CHARACTER VARYING(80),
    estado    CHARACTER(2),
    criado_em TIMESTAMP WITHOUT TIME ZONE DEFAULT now(),
    ativo     BOOLEAN DEFAULT true
);

COMMENT ON TABLE public.clientes IS 'Tabela de clientes do e-commerce';

-- Categorias
CREATE TABLE public.categorias (
    id        SERIAL,
    nome      CHARACTER VARYING(60) NOT NULL,
    descricao TEXT,
    pai_id    INTEGER
);

-- Produtos
CREATE TABLE public.produtos (
    id           SERIAL,
    nome         CHARACTER VARYING(200) NOT NULL,
    descricao    TEXT,
    preco        NUMERIC(10,2) NOT NULL,
    estoque      INTEGER DEFAULT 0 NOT NULL,
    categoria_id INTEGER,
    sku          CHARACTER VARYING(50),
    peso_kg      NUMERIC(6,3),
    criado_em    TIMESTAMP WITHOUT TIME ZONE DEFAULT now(),
    ativo        BOOLEAN DEFAULT true,
    CONSTRAINT produtos_estoque_check CHECK ((estoque >= 0)),
    CONSTRAINT produtos_preco_check   CHECK ((preco >= (0)::NUMERIC))
);

COMMENT ON TABLE public.produtos IS 'Catálogo de produtos disponíveis';

-- Pedidos
CREATE TABLE public.pedidos (
    id               SERIAL,
    cliente_id       INTEGER NOT NULL,
    status           CHARACTER VARYING(30) DEFAULT 'pendente' NOT NULL,
    total            NUMERIC(12,2),
    endereco_entrega TEXT,
    criado_em        TIMESTAMP WITHOUT TIME ZONE DEFAULT now(),
    atualizado_em    TIMESTAMP WITHOUT TIME ZONE DEFAULT now(),
    CONSTRAINT pedidos_status_check CHECK (
        (status)::TEXT = ANY (
            ARRAY['pendente','confirmado','enviado','entregue','cancelado']::TEXT[]
        )
    )
);

COMMENT ON TABLE public.pedidos IS 'Pedidos realizados pelos clientes';

-- Itens do Pedido
CREATE TABLE public.itens_pedido (
    id         SERIAL,
    pedido_id  INTEGER NOT NULL,
    produto_id INTEGER NOT NULL,
    quantidade INTEGER NOT NULL,
    preco_unit NUMERIC(10,2) NOT NULL,
    subtotal   NUMERIC(12,2) GENERATED ALWAYS AS (
        (quantidade::NUMERIC * preco_unit)
    ) STORED,
    CONSTRAINT itens_pedido_quantidade_check CHECK ((quantidade > 0))
);

-- Pagamentos
CREATE TABLE public.pagamentos (
    id           SERIAL,
    pedido_id    INTEGER NOT NULL,
    metodo       CHARACTER VARYING(30),
    valor        NUMERIC(12,2),
    status       CHARACTER VARYING(20) DEFAULT 'pendente',
    transacao_id CHARACTER VARYING(100),
    pago_em      TIMESTAMP WITHOUT TIME ZONE,
    CONSTRAINT pagamentos_metodo_check CHECK (
        (metodo)::TEXT = ANY (
            ARRAY['cartao','pix','boleto','transferencia']::TEXT[]
        )
    ),
    CONSTRAINT pagamentos_status_check CHECK (
        (status)::TEXT = ANY (
            ARRAY['pendente','aprovado','recusado','estornado']::TEXT[]
        )
    )
);

-- Avaliações
CREATE TABLE public.avaliacoes (
    id         SERIAL,
    produto_id INTEGER,
    cliente_id INTEGER,
    nota       SMALLINT,
    comentario TEXT,
    criado_em  TIMESTAMP WITHOUT TIME ZONE DEFAULT now(),
    CONSTRAINT avaliacoes_nota_check CHECK ((nota >= 1) AND (nota <= 5))
);

-- Movimentações de Estoque
CREATE TABLE public.movimentacoes_estoque (
    id         SERIAL,
    produto_id INTEGER,
    tipo       CHARACTER VARYING(20),
    quantidade INTEGER NOT NULL,
    motivo     TEXT,
    criado_em  TIMESTAMP WITHOUT TIME ZONE DEFAULT now(),
    CONSTRAINT movimentacoes_estoque_tipo_check CHECK (
        (tipo)::TEXT = ANY (
            ARRAY['entrada','saida','ajuste','devolucao']::TEXT[]
        )
    )
);

-- ============================================================
-- PRIMARY KEYS
-- ============================================================
ALTER TABLE ONLY public.clientes
    ADD CONSTRAINT clientes_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.categorias
    ADD CONSTRAINT categorias_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.produtos
    ADD CONSTRAINT produtos_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.pedidos
    ADD CONSTRAINT pedidos_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.itens_pedido
    ADD CONSTRAINT itens_pedido_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.pagamentos
    ADD CONSTRAINT pagamentos_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.avaliacoes
    ADD CONSTRAINT avaliacoes_pkey PRIMARY KEY (id);

ALTER TABLE ONLY public.movimentacoes_estoque
    ADD CONSTRAINT movimentacoes_estoque_pkey PRIMARY KEY (id);

-- ============================================================
-- UNIQUE CONSTRAINTS
-- ============================================================
ALTER TABLE ONLY public.clientes
    ADD CONSTRAINT clientes_email_key UNIQUE (email);

ALTER TABLE ONLY public.clientes
    ADD CONSTRAINT clientes_cpf_key UNIQUE (cpf);

ALTER TABLE ONLY public.produtos
    ADD CONSTRAINT produtos_sku_key UNIQUE (sku);

-- ============================================================
-- FOREIGN KEYS
-- ============================================================
ALTER TABLE ONLY public.categorias
    ADD CONSTRAINT categorias_pai_id_fkey
    FOREIGN KEY (pai_id) REFERENCES public.categorias(id);

ALTER TABLE ONLY public.produtos
    ADD CONSTRAINT produtos_categoria_id_fkey
    FOREIGN KEY (categoria_id) REFERENCES public.categorias(id);
-- NOTA: FK sem índice intencional — detectado pelo agente como Missing Index

ALTER TABLE ONLY public.pedidos
    ADD CONSTRAINT pedidos_cliente_id_fkey
    FOREIGN KEY (cliente_id) REFERENCES public.clientes(id);

ALTER TABLE ONLY public.itens_pedido
    ADD CONSTRAINT itens_pedido_pedido_id_fkey
    FOREIGN KEY (pedido_id) REFERENCES public.pedidos(id)
    ON DELETE CASCADE;

ALTER TABLE ONLY public.itens_pedido
    ADD CONSTRAINT itens_pedido_produto_id_fkey
    FOREIGN KEY (produto_id) REFERENCES public.produtos(id);

ALTER TABLE ONLY public.pagamentos
    ADD CONSTRAINT pagamentos_pedido_id_fkey
    FOREIGN KEY (pedido_id) REFERENCES public.pedidos(id);

ALTER TABLE ONLY public.avaliacoes
    ADD CONSTRAINT avaliacoes_produto_id_fkey
    FOREIGN KEY (produto_id) REFERENCES public.produtos(id);
-- NOTA: FK sem índice intencional — detectado pelo agente como Missing Index

ALTER TABLE ONLY public.avaliacoes
    ADD CONSTRAINT avaliacoes_cliente_id_fkey
    FOREIGN KEY (cliente_id) REFERENCES public.clientes(id);

ALTER TABLE ONLY public.movimentacoes_estoque
    ADD CONSTRAINT movimentacoes_estoque_produto_id_fkey
    FOREIGN KEY (produto_id) REFERENCES public.produtos(id);

-- ============================================================
-- ÍNDICES (idx_produtos(categoria_id) e avaliacoes(produto_id)
-- omitidos propositalmente para demonstração do diagnóstico)
-- ============================================================
CREATE INDEX idx_pedidos_cliente_id
    ON public.pedidos USING btree (cliente_id);

CREATE INDEX idx_itens_pedido_id
    ON public.itens_pedido USING btree (pedido_id);

CREATE INDEX idx_pagamentos_pedido_id
    ON public.pagamentos USING btree (pedido_id);

-- ============================================================
-- VIEWS
-- ============================================================
CREATE VIEW public.vw_pedidos_completos AS
SELECT
    p.id          AS pedido_id,
    c.nome        AS cliente,
    c.email,
    p.status,
    p.total,
    p.criado_em,
    COUNT(i.id)   AS qtd_itens,
    pg.status     AS status_pagamento,
    pg.metodo     AS metodo_pagamento
FROM public.pedidos p
JOIN public.clientes c          ON c.id  = p.cliente_id
LEFT JOIN public.itens_pedido i ON i.pedido_id = p.id
LEFT JOIN public.pagamentos pg  ON pg.pedido_id = p.id
GROUP BY p.id, c.nome, c.email, p.status, p.total,
         p.criado_em, pg.status, pg.metodo;

CREATE VIEW public.vw_estoque_critico AS
SELECT id, nome, estoque, preco
FROM public.produtos
WHERE (estoque < 20) AND (ativo = true)
ORDER BY estoque;

-- ============================================================
-- DADOS — CATEGORIAS (8 registros)
-- ============================================================
INSERT INTO public.categorias (id, nome, descricao, pai_id) VALUES
    (1, 'Eletrônicos',  'Produtos eletrônicos em geral', NULL),
    (2, 'Computadores', 'Computadores e acessórios',     1),
    (3, 'Smartphones',  'Celulares e acessórios',        1),
    (4, 'Periféricos',  'Teclados, mouses, monitores',   1),
    (5, 'Casa e Jardim','Itens para casa e jardim',      NULL),
    (6, 'Esporte',      'Artigos esportivos',            NULL),
    (7, 'Livros',       'Livros físicos e digitais',     NULL),
    (8, 'Games',        'Jogos e consoles',              1);

SELECT pg_catalog.setval('public.categorias_id_seq', 8, true);

-- ============================================================
-- DADOS — PRODUTOS (20 registros)
-- ============================================================
INSERT INTO public.produtos
    (id, nome, preco, estoque, categoria_id, sku, peso_kg) VALUES
    (1,  'Notebook Dell Inspiron 15',   3299.90,  45, 2, 'DELL-INS-001', 1.850),
    (2,  'MacBook Air M2',              9499.00,  18, 2, 'APPL-MBA-002', 1.240),
    (3,  'Monitor LG 27" 4K',           2199.00,  30, 4, 'LG-MON-003',   5.200),
    (4,  'Teclado Mecânico Redragon',    349.90,  80, 4, 'RED-TEC-004',  0.950),
    (5,  'Mouse Logitech MX Master 3',   599.00,  65, 4, 'LOG-MOU-005',  0.140),
    (6,  'iPhone 15 Pro',               8999.00,  22, 3, 'APPL-IPH-006', 0.190),
    (7,  'Samsung Galaxy S24',          5499.00,  35, 3, 'SAM-GAL-007',  0.170),
    (8,  'SSD Kingston 1TB NVMe',        499.90, 120, 2, 'KIN-SSD-008',  0.050),
    (9,  'Headset Sony WH-1000XM5',     2299.00,  40, 1, 'SON-HED-009',  0.250),
    (10, 'Cadeira Gamer ThunderX3',     1899.00,  15, 6, 'THU-CAD-010', 18.000),
    (11, 'PS5 Standard Edition',        4499.00,   8, 8, 'SON-PS5-011',  3.900),
    (12, 'Xbox Series X',               4299.00,  10, 8, 'MSF-XBX-012',  4.450),
    (13, 'Nintendo Switch OLED',        2799.00,  25, 8, 'NIN-NSW-013',  0.420),
    (14, 'Livro Clean Code',              89.90, 200, 7, 'LIV-CLN-014',  0.520),
    (15, 'Livro Design Patterns',         79.90, 150, 7, 'LIV-DES-015',  0.480),
    (16, 'Webcam Logitech C920',          479.00,  55, 4, 'LOG-WEB-016',  0.160),
    (17, 'Impressora HP LaserJet',       1399.00,  20, 1, 'HP-IMP-017',   8.500),
    (18, 'Tablet iPad Air',             4999.00,  28, 3, 'APPL-IPD-018', 0.460),
    (19, 'Smartwatch Apple Watch S9',   4299.00,  32, 1, 'APPL-AWT-019', 0.040),
    (20, 'Roteador TP-Link AX3000',      599.00,  75, 1, 'TPL-ROT-020',  0.460);

SELECT pg_catalog.setval('public.produtos_id_seq', 20, true);

-- ============================================================
-- DADOS — CLIENTES (50 registros)
-- ============================================================
INSERT INTO public.clientes
    (id, nome, email, cpf, telefone, cidade, estado) VALUES
    (1,  'Ana Souza',           'ana.souza@email.com',       '123.456.789-00', '(48) 99901-0001', 'Florianópolis',     'SC'),
    (2,  'Bruno Lima',          'bruno.lima@email.com',      '234.567.890-11', '(11) 99902-0002', 'São Paulo',         'SP'),
    (3,  'Carla Mendes',        'carla.mendes@email.com',    '345.678.901-22', '(21) 99903-0003', 'Rio de Janeiro',    'RJ'),
    (4,  'Diego Castro',        'diego.castro@email.com',    '456.789.012-33', '(31) 99904-0004', 'Belo Horizonte',    'MG'),
    (5,  'Eva Rodrigues',       'eva.rodrigues@email.com',   '567.890.123-44', '(41) 99905-0005', 'Curitiba',          'PR'),
    (6,  'Fábio Almeida',       'fabio.almeida@email.com',   '678.901.234-55', '(51) 99906-0006', 'Porto Alegre',      'RS'),
    (7,  'Gabi Ferreira',       'gabi.ferreira@email.com',   '789.012.345-66', '(61) 99907-0007', 'Brasília',          'DF'),
    (8,  'Henrique Nunes',      'henrique.nunes@email.com',  '890.123.456-77', '(71) 99908-0008', 'Salvador',          'BA'),
    (9,  'Isabela Costa',       'isabela.costa@email.com',   '901.234.567-88', '(81) 99909-0009', 'Recife',            'PE'),
    (10, 'João Oliveira',       'joao.oliveira@email.com',   '012.345.678-99', '(85) 99910-0010', 'Fortaleza',         'CE'),
    (11, 'Karen Pinto',         'karen.pinto@email.com',     '111.222.333-44', '(92) 99911-0011', 'Manaus',            'AM'),
    (12, 'Lucas Barbosa',       'lucas.barbosa@email.com',   '222.333.444-55', '(62) 99912-0012', 'Goiânia',           'GO'),
    (13, 'Marina Gomes',        'marina.gomes@email.com',    '333.444.555-66', '(27) 99913-0013', 'Vitória',           'ES'),
    (14, 'Nathan Carvalho',     'nathan.carvalho@email.com', '444.555.666-77', '(98) 99914-0014', 'São Luís',          'MA'),
    (15, 'Olivia Araújo',       'olivia.araujo@email.com',   '555.666.777-88', '(83) 99915-0015', 'João Pessoa',       'PB'),
    (16, 'Paulo Melo',          'paulo.melo@email.com',      '666.777.888-99', '(68) 99916-0016', 'Rio Branco',        'AC'),
    (17, 'Quésia Teixeira',     'quesia.teixeira@email.com', '777.888.999-00', '(65) 99917-0017', 'Cuiabá',            'MT'),
    (18, 'Rafael Monteiro',     'rafael.monteiro@email.com', '888.999.000-11', '(67) 99918-0018', 'Campo Grande',      'MS'),
    (19, 'Sandra Vieira',       'sandra.vieira@email.com',   '999.000.111-22', '(95) 99919-0019', 'Boa Vista',         'RR'),
    (20, 'Tiago Pereira',       'tiago.pereira@email.com',   '010.111.222-33', '(96) 99920-0020', 'Macapá',            'AP'),
    (21, 'Ursula Santos',       'ursula.santos@email.com',   '020.222.333-44', '(79) 99921-0021', 'Aracaju',           'SE'),
    (22, 'Victor Ramos',        'victor.ramos@email.com',    '030.333.444-55', '(82) 99922-0022', 'Maceió',            'AL'),
    (23, 'Wanessa Cruz',        'wanessa.cruz@email.com',    '040.444.555-66', '(86) 99923-0023', 'Teresina',          'PI'),
    (24, 'Xavier Leal',         'xavier.leal@email.com',     '050.555.666-77', '(84) 99924-0024', 'Natal',             'RN'),
    (25, 'Yasmin Fonseca',      'yasmin.fonseca@email.com',  '060.666.777-88', '(88) 99925-0025', 'Caucaia',           'CE'),
    (26, 'Zeca Moraes',         'zeca.moraes@email.com',     '070.777.888-99', '(47) 99926-0026', 'Joinville',         'SC'),
    (27, 'Aline Ribeiro',       'aline.ribeiro@email.com',   '080.888.999-00', '(44) 99927-0027', 'Maringá',           'PR'),
    (28, 'Bernardo Dias',       'bernardo.dias@email.com',   '090.999.000-11', '(43) 99928-0028', 'Londrina',          'PR'),
    (29, 'Cecília Andrade',     'cecilia.andrade@email.com', '001.010.111-22', '(19) 99929-0029', 'Campinas',          'SP'),
    (30, 'Danilo Cardoso',      'danilo.cardoso@email.com',  '002.020.222-33', '(16) 99930-0030', 'Ribeirão Preto',    'SP'),
    (31, 'Eliane Freitas',      'eliane.freitas@email.com',  '003.030.333-44', '(17) 99931-0031', 'São José Rio Preto','SP'),
    (32, 'Flavio Guimarães',    'flavio.guimaraes@email.com','004.040.444-55', '(14) 99932-0032', 'Bauru',             'SP'),
    (33, 'Glória Correia',      'gloria.correia@email.com',  '005.050.555-66', '(12) 99933-0033', 'São José dos Campos','SP'),
    (34, 'Hélio Martins',       'helio.martins@email.com',   '006.060.666-77', '(13) 99934-0034', 'Santos',            'SP'),
    (35, 'Ingrid Nogueira',     'ingrid.nogueira@email.com', '007.070.777-88', '(15) 99935-0035', 'Sorocaba',          'SP'),
    (36, 'Júlio Borges',        'julio.borges@email.com',    '008.080.888-99', '(18) 99936-0036', 'Presidente Prudente','SP'),
    (37, 'Kelly Azevedo',       'kelly.azevedo@email.com',   '009.090.999-00', '(32) 99937-0037', 'Juiz de Fora',      'MG'),
    (38, 'Leandro Cunha',       'leandro.cunha@email.com',   '011.121.131-41', '(33) 99938-0038', 'Uberlândia',        'MG'),
    (39, 'Marcela Torres',      'marcela.torres@email.com',  '022.232.242-52', '(34) 99939-0039', 'Uberaba',           'MG'),
    (40, 'Nicolas Vasconcelos', 'nicolas.vasc@email.com',    '033.343.353-63', '(35) 99940-0040', 'Poços de Caldas',   'MG'),
    (41, 'Odete Pacheco',       'odete.pacheco@email.com',   '044.454.464-74', '(38) 99941-0041', 'Montes Claros',     'MG'),
    (42, 'Pedro Cavalcanti',    'pedro.cavalcanti@email.com','055.565.575-85', '(37) 99942-0042', 'Divinópolis',       'MG'),
    (43, 'Quitéria Macedo',     'quiteria.macedo@email.com', '066.676.686-96', '(75) 99943-0043', 'Feira de Santana',  'BA'),
    (44, 'Roberta Lopes',       'roberta.lopes@email.com',   '077.787.797-07', '(73) 99944-0044', 'Ilhéus',            'BA'),
    (45, 'Sérgio Campos',       'sergio.campos@email.com',   '088.898.808-18', '(74) 99945-0045', 'Vitória da Conquista','BA'),
    (46, 'Tatiana Rocha',       'tatiana.rocha@email.com',   '099.909.919-29', '(77) 99946-0046', 'Barreiras',         'BA'),
    (47, 'Ulisses Moreira',     'ulisses.moreira@email.com', '100.101.102-03', '(91) 99947-0047', 'Belém',             'PA'),
    (48, 'Vera Nascimento',     'vera.nascimento@email.com', '200.201.202-03', '(93) 99948-0048', 'Santarém',          'PA'),
    (49, 'Wagner Pires',        'wagner.pires@email.com',    '300.301.302-03', '(94) 99949-0049', 'Marabá',            'PA'),
    (50, 'Ximena Duarte',       'ximena.duarte@email.com',   '400.401.402-03', '(89) 99950-0050', 'Parnaíba',          'PI');

SELECT pg_catalog.setval('public.clientes_id_seq', 50, true);

-- ============================================================
-- DADOS — PEDIDOS (30 registros)
-- ============================================================
INSERT INTO public.pedidos
    (id, cliente_id, status, total, endereco_entrega, criado_em, atualizado_em) VALUES
    (1,  1,  'entregue',   3649.80, 'Rua das Flores, 123 - Florianópolis/SC',      NOW() - INTERVAL '30 days', NOW() - INTERVAL '28 days'),
    (2,  2,  'entregue',   9499.00, 'Av. Paulista, 1000 - São Paulo/SP',           NOW() - INTERVAL '28 days', NOW() - INTERVAL '26 days'),
    (3,  3,  'enviado',    2198.90, 'Rua Copacabana, 55 - Rio de Janeiro/RJ',      NOW() - INTERVAL '5 days',  NOW() - INTERVAL '4 days'),
    (4,  4,  'confirmado', 1899.00, 'Av. Afonso Pena, 200 - BH/MG',               NOW() - INTERVAL '2 days',  NOW() - INTERVAL '2 days'),
    (5,  5,  'entregue',   8999.00, 'Rua XV de Novembro, 10 - Curitiba/PR',        NOW() - INTERVAL '20 days', NOW() - INTERVAL '18 days'),
    (6,  6,  'cancelado',   599.00, 'Av. Ipiranga, 1 - Porto Alegre/RS',           NOW() - INTERVAL '15 days', NOW() - INTERVAL '14 days'),
    (7,  7,  'entregue',   4499.00, 'SQS 308, Bloco A - Brasília/DF',              NOW() - INTERVAL '10 days', NOW() - INTERVAL '8 days'),
    (8,  8,  'pendente',   2299.00, 'Av. ACM, 3500 - Salvador/BA',                 NOW() - INTERVAL '1 day',   NOW() - INTERVAL '1 day'),
    (9,  9,  'enviado',    5499.00, 'Rua da Aurora, 444 - Recife/PE',              NOW() - INTERVAL '3 days',  NOW() - INTERVAL '2 days'),
    (10, 10, 'entregue',    349.90, 'Av. Washington Soares, 900 - Fortaleza/CE',   NOW() - INTERVAL '12 days', NOW() - INTERVAL '10 days'),
    (11, 1,  'entregue',    599.00, 'Rua das Flores, 123 - Florianópolis/SC',      NOW() - INTERVAL '25 days', NOW() - INTERVAL '23 days'),
    (12, 2,  'confirmado', 4299.00, 'Av. Paulista, 1000 - São Paulo/SP',           NOW() - INTERVAL '1 day',   NOW() - INTERVAL '1 day'),
    (13, 3,  'entregue',    499.90, 'Rua Copacabana, 55 - Rio de Janeiro/RJ',      NOW() - INTERVAL '18 days', NOW() - INTERVAL '16 days'),
    (14, 4,  'pendente',   2799.00, 'Av. Afonso Pena, 200 - BH/MG',               NOW(),                      NOW()),
    (15, 5,  'entregue',   4999.00, 'Rua XV de Novembro, 10 - Curitiba/PR',        NOW() - INTERVAL '22 days', NOW() - INTERVAL '20 days'),
    (16, 11, 'entregue',     89.90, 'Av. Eduardo Ribeiro, 500 - Manaus/AM',        NOW() - INTERVAL '8 days',  NOW() - INTERVAL '6 days'),
    (17, 12, 'enviado',    1399.00, 'Av. Anhanguera, 100 - Goiânia/GO',            NOW() - INTERVAL '4 days',  NOW() - INTERVAL '3 days'),
    (18, 13, 'confirmado', 4299.00, 'Av. Jerônimo Monteiro, 1 - Vitória/ES',       NOW() - INTERVAL '2 days',  NOW() - INTERVAL '2 days'),
    (19, 14, 'pendente',    599.00, 'Rua Grande, 10 - São Luís/MA',                NOW(),                      NOW()),
    (20, 15, 'entregue',     79.90, 'Av. Epitácio Pessoa, 200 - João Pessoa/PB',   NOW() - INTERVAL '9 days',  NOW() - INTERVAL '7 days'),
    (21, 16, 'cancelado',  3299.90, 'Av. Brasil, 50 - Rio Branco/AC',              NOW() - INTERVAL '14 days', NOW() - INTERVAL '13 days'),
    (22, 17, 'entregue',    479.00, 'Av. Historiador Rubens Mendonça - Cuiabá/MT', NOW() - INTERVAL '7 days',  NOW() - INTERVAL '5 days'),
    (23, 18, 'enviado',    2199.00, 'Av. Afonso Pena, 1 - Campo Grande/MS',        NOW() - INTERVAL '6 days',  NOW() - INTERVAL '5 days'),
    (24, 19, 'pendente',   8999.00, 'Av. Ville Roy, 1 - Boa Vista/RR',             NOW(),                      NOW()),
    (25, 20, 'entregue',    349.90, 'Rua São José, 1 - Macapá/AP',                 NOW() - INTERVAL '11 days', NOW() - INTERVAL '9 days'),
    (26, 21, 'confirmado',  599.00, 'Av. Barão de Maruim, 1 - Aracaju/SE',         NOW() - INTERVAL '3 days',  NOW() - INTERVAL '3 days'),
    (27, 22, 'entregue',   5499.00, 'Av. Fernandes Lima, 1 - Maceió/AL',           NOW() - INTERVAL '16 days', NOW() - INTERVAL '14 days'),
    (28, 23, 'pendente',   9499.00, 'Av. Frei Serafim, 1 - Teresina/PI',           NOW(),                      NOW()),
    (29, 24, 'enviado',    2299.00, 'Av. Deodoro, 1 - Natal/RN',                   NOW() - INTERVAL '5 days',  NOW() - INTERVAL '4 days'),
    (30, 25, 'entregue',   4499.00, 'Rua 24 de Maio, 1 - Caucaia/CE',              NOW() - INTERVAL '19 days', NOW() - INTERVAL '17 days');

SELECT pg_catalog.setval('public.pedidos_id_seq', 30, true);

-- ============================================================
-- DADOS — ITENS DO PEDIDO (30 registros)
-- ============================================================
INSERT INTO public.itens_pedido
    (id, pedido_id, produto_id, quantidade, preco_unit) VALUES
    (1,  1,  1,  1, 3299.90),
    (2,  1,  4,  1,  349.90),
    (3,  2,  2,  1, 9499.00),
    (4,  3,  3,  1, 2199.00),
    (5,  3,  16, 1,  479.00),
    (6,  4,  10, 1, 1899.00),
    (7,  5,  6,  1, 8999.00),
    (8,  6,  5,  1,  599.00),
    (9,  7,  11, 1, 4499.00),
    (10, 8,  9,  1, 2299.00),
    (11, 9,  7,  1, 5499.00),
    (12, 10, 4,  1,  349.90),
    (13, 11, 5,  1,  599.00),
    (14, 12, 12, 1, 4299.00),
    (15, 13, 8,  1,  499.90),
    (16, 14, 13, 1, 2799.00),
    (17, 15, 18, 1, 4999.00),
    (18, 16, 14, 1,   89.90),
    (19, 17, 17, 1, 1399.00),
    (20, 18, 19, 1, 4299.00),
    (21, 19, 3,  1, 2199.00),
    (22, 20, 4,  1,  349.90),
    (23, 21, 5,  1,  599.00),
    (24, 22, 7,  1, 5499.00),
    (25, 23, 3,  1, 2199.00),
    (26, 24, 6,  1, 8999.00),
    (27, 25, 4,  1,  349.90),
    (28, 26, 5,  1,  599.00),
    (29, 27, 7,  1, 5499.00),
    (30, 29, 9,  1, 2299.00);

SELECT pg_catalog.setval('public.itens_pedido_id_seq', 30, true);

-- ============================================================
-- DADOS — PAGAMENTOS (17 registros)
-- ============================================================
INSERT INTO public.pagamentos
    (id, pedido_id, metodo, valor, status, transacao_id, pago_em) VALUES
    (1,  1,  'cartao',       3649.80, 'aprovado', 'TXN-0001',    NOW() - INTERVAL '30 days'),
    (2,  2,  'pix',          9499.00, 'aprovado', 'TXN-0002',    NOW() - INTERVAL '28 days'),
    (3,  3,  'cartao',       2198.90, 'aprovado', 'TXN-0003',    NOW() - INTERVAL '5 days'),
    (4,  5,  'pix',          8999.00, 'aprovado', 'TXN-0005',    NOW() - INTERVAL '20 days'),
    (5,  6,  'boleto',        599.00, 'recusado', 'TXN-0006',    NULL),
    (6,  7,  'cartao',       4499.00, 'aprovado', 'TXN-0007',    NOW() - INTERVAL '10 days'),
    (7,  9,  'transferencia',5499.00, 'aprovado', 'TXN-0009',    NOW() - INTERVAL '3 days'),
    (8,  10, 'pix',           349.90, 'aprovado', 'TXN-0010',    NOW() - INTERVAL '12 days'),
    (9,  11, 'cartao',        599.00, 'aprovado', 'TXN-0011',    NOW() - INTERVAL '25 days'),
    (10, 13, 'pix',           499.90, 'aprovado', 'TXN-0013',    NOW() - INTERVAL '18 days'),
    (11, 15, 'cartao',       4999.00, 'aprovado', 'TXN-0015',    NOW() - INTERVAL '22 days'),
    (12, 16, 'pix',            89.90, 'aprovado', 'TXN-0016',    NOW() - INTERVAL '8 days'),
    (13, 20, 'pix',           349.90, 'aprovado', 'TXN-0020',    NOW() - INTERVAL '11 days'),
    (14, 21, 'boleto',        599.00, 'recusado', 'TXN-0021-R',  NULL),
    (15, 21, 'pix',           599.00, 'aprovado', 'TXN-0021-OK', NOW() - INTERVAL '3 days'),
    (16, 22, 'cartao',        479.00, 'aprovado', 'TXN-0022',    NOW() - INTERVAL '7 days'),
    (17, 27, 'transferencia',5499.00, 'aprovado', 'TXN-0027',    NOW() - INTERVAL '16 days');

SELECT pg_catalog.setval('public.pagamentos_id_seq', 17, true);

-- ============================================================
-- DADOS — AVALIAÇÕES (14 registros)
-- ============================================================
INSERT INTO public.avaliacoes
    (id, produto_id, cliente_id, nota, comentario) VALUES
    (1,  1,  1,  5, 'Excelente notebook, muito rápido!'),
    (2,  2,  2,  5, 'MacBook perfeito, bateria incrível.'),
    (3,  4,  10, 4, 'Teclado bom, mas switches poderiam ser melhores.'),
    (4,  6,  5,  5, 'iPhone excepcional, câmera fantástica.'),
    (5,  7,  9,  4, 'Ótimo Samsung, recomendo.'),
    (6,  11, 7,  5, 'PS5 é incrível, vale cada centavo!'),
    (7,  9,  8,  4, 'Headset com cancelamento de ruído excelente.'),
    (8,  10, 4,  3, 'Cadeira confortável mas entrega demorou.'),
    (9,  8,  13, 5, 'SSD ultrarrápido, boot em 5 segundos!'),
    (10, 18, 15, 4, 'iPad muito bom para trabalho e entretenimento.'),
    (11, 14, 16, 5, 'Clean Code mudou minha forma de programar!'),
    (12, 1,  29, 4, 'Bom custo-benefício.'),
    (13, 3,  33, 5, 'Monitor 4K incrível, cores vivas.'),
    (14, 5,  11, 4, 'Mouse preciso, ergonômico.');

SELECT pg_catalog.setval('public.avaliacoes_id_seq', 14, true);

-- ============================================================
-- DADOS — MOVIMENTAÇÕES DE ESTOQUE (12 registros)
-- ============================================================
INSERT INTO public.movimentacoes_estoque
    (id, produto_id, tipo, quantidade, motivo) VALUES
    (1,  1,  'entrada',   50, 'Compra inicial de estoque'),
    (2,  1,  'saida',      5, 'Vendas processadas'),
    (3,  2,  'entrada',   20, 'Compra inicial de estoque'),
    (4,  2,  'saida',      2, 'Vendas processadas'),
    (5,  6,  'entrada',   30, 'Reposição de estoque'),
    (6,  6,  'saida',      8, 'Vendas processadas'),
    (7,  11, 'entrada',   15, 'Compra inicial de estoque'),
    (8,  11, 'saida',      7, 'Vendas processadas'),
    (9,  4,  'devolucao',  1, 'Cliente devolveu produto com defeito'),
    (10, 8,  'entrada',  150, 'Grande reposição NVMe'),
    (11, 8,  'saida',     30, 'Vendas alto volume'),
    (12, 10, 'ajuste',    -2, 'Inventário físico - divergência encontrada');

SELECT pg_catalog.setval('public.movimentacoes_estoque_id_seq', 12, true);

-- ============================================================
-- VERIFICAÇÃO FINAL
-- ============================================================
SELECT 'clientes'              AS tabela, COUNT(*) AS registros FROM public.clientes              UNION ALL
SELECT 'categorias',                      COUNT(*)             FROM public.categorias             UNION ALL
SELECT 'produtos',                        COUNT(*)             FROM public.produtos               UNION ALL
SELECT 'pedidos',                         COUNT(*)             FROM public.pedidos                UNION ALL
SELECT 'itens_pedido',                    COUNT(*)             FROM public.itens_pedido           UNION ALL
SELECT 'pagamentos',                      COUNT(*)             FROM public.pagamentos             UNION ALL
SELECT 'avaliacoes',                      COUNT(*)             FROM public.avaliacoes             UNION ALL
SELECT 'movimentacoes_estoque',           COUNT(*)             FROM public.movimentacoes_estoque
ORDER BY 1;