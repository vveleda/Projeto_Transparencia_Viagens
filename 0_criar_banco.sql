-- =============================================================================
-- 0_criar_banco.sql
-- -----------------------------------------------------------------------------
-- Fase 0 do pipeline (Arquitetura Medallion).
-- Cria o banco "transparencia" e as 8 tabelas do projeto:
--   - 4 tabelas RAW    -> cópia fiel do CSV, tudo VARCHAR, sem constraints.
--   - 4 tabelas SILVER -> dados tipados (DECIMAL/DATE), com PK, FK e
--                         2 constraints extras (NOT NULL / CHECK / UNIQUE)
--                         por tabela, conforme o item 5.5 do enunciado.
--
-- Como executar (via terminal, fora do Python):
--   psql -U postgres -f 0_criar_banco.sql
--
-- Observação: o comando CREATE DATABASE não pode rodar dentro da mesma
-- transação/conexão que os CREATE TABLE (regra do PostgreSQL). Por isso
-- o script primeiro cria o banco e, em seguida, usa "\c" (comando do
-- psql) para trocar de conexão e criar as tabelas dentro dele.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Criação do banco de dados
-- -----------------------------------------------------------------------------
DROP DATABASE IF EXISTS transparencia;
CREATE DATABASE transparencia;

\c transparencia

-- =============================================================================
-- CAMADA RAW
-- -----------------------------------------------------------------------------
-- Cópia fiel dos 4 CSVs do Portal da Transparência. Todas as colunas são
-- VARCHAR e nenhuma constraint é aplicada aqui: o objetivo da Raw é
-- preservar o dado exatamente como ele chegou da fonte (rastreabilidade
-- e auditoria), mesmo que venha com formato de data BR, vírgula decimal,
-- valores em branco, duplicados etc. Qualquer limpeza acontece só na
-- camada Silver (Fase 2).
-- =============================================================================

DROP TABLE IF EXISTS raw_viagem CASCADE;
CREATE TABLE raw_viagem (
    id_viagem                 VARCHAR(30),
    num_proposta               VARCHAR(30),
    situacao                   VARCHAR(60),
    viagem_urgente              VARCHAR(10),
    justificativa_urgencia      VARCHAR(4000),
    cod_orgao_superior          VARCHAR(30),
    nome_orgao_superior         VARCHAR(255),
    cod_orgao_solicitante       VARCHAR(30),
    nome_orgao_solicitante      VARCHAR(255),
    cpf_viajante                VARCHAR(30),
    nome_viajante               VARCHAR(255),
    cargo                       VARCHAR(255),
    funcao                      VARCHAR(255),
    descricao_funcao            VARCHAR(255),
    data_inicio                 VARCHAR(20),
    data_fim                    VARCHAR(20),
    destinos                    VARCHAR(4000),
    motivo                      VARCHAR(4000),
    valor_diarias                VARCHAR(30),
    valor_passagens              VARCHAR(30),
    valor_devolucao              VARCHAR(30),
    valor_outros_gastos          VARCHAR(30)
);

DROP TABLE IF EXISTS raw_pagamento CASCADE;
CREATE TABLE raw_pagamento (
    id_viagem                 VARCHAR(30),
    num_proposta               VARCHAR(30),
    cod_orgao_superior          VARCHAR(30),
    nome_orgao_superior         VARCHAR(255),
    cod_orgao_pagador           VARCHAR(30),
    nome_orgao_pagador          VARCHAR(255),
    cod_ug_pagadora              VARCHAR(30),
    nome_ug_pagadora             VARCHAR(255),
    tipo_pagamento               VARCHAR(60),
    valor                        VARCHAR(30)
);

DROP TABLE IF EXISTS raw_passagem CASCADE;
CREATE TABLE raw_passagem (
    id_viagem                 VARCHAR(30),
    num_proposta               VARCHAR(30),
    meio_transporte              VARCHAR(60),
    pais_origem_ida              VARCHAR(80),
    uf_origem_ida                 VARCHAR(60),
    cidade_origem_ida             VARCHAR(120),
    pais_destino_ida              VARCHAR(80),
    uf_destino_ida                VARCHAR(60),
    cidade_destino_ida            VARCHAR(120),
    pais_origem_volta             VARCHAR(80),
    uf_origem_volta                VARCHAR(60),
    cidade_origem_volta            VARCHAR(120),
    pais_destino_volta             VARCHAR(80),
    uf_destino_volta                VARCHAR(60),
    cidade_destino_volta            VARCHAR(120),
    valor_passagem                   VARCHAR(30),
    taxa_servico                     VARCHAR(30),
    data_emissao                     VARCHAR(20),
    hora_emissao                     VARCHAR(20)
);

DROP TABLE IF EXISTS raw_trecho CASCADE;
CREATE TABLE raw_trecho (
    id_viagem                 VARCHAR(30),
    num_proposta               VARCHAR(30),
    sequencia_trecho             VARCHAR(10),
    origem_data                   VARCHAR(20),
    origem_pais                    VARCHAR(80),
    origem_uf                      VARCHAR(60),
    origem_cidade                   VARCHAR(120),
    destino_data                     VARCHAR(20),
    destino_pais                      VARCHAR(80),
    destino_uf                        VARCHAR(60),
    destino_cidade                     VARCHAR(120),
    meio_transporte                    VARCHAR(60),
    numero_diarias                      VARCHAR(30),
    missao                               VARCHAR(10)
);


-- =============================================================================
-- CAMADA SILVER
-- -----------------------------------------------------------------------------
-- Dados limpos e tipados. A ordem de criação importa por causa das FKs:
-- silver_viagem é a tabela "pai" e precisa existir antes das tabelas
-- "filhas" (silver_pagamento, silver_passagem, silver_trecho), que
-- referenciam id_viagem.
-- =============================================================================

DROP TABLE IF EXISTS silver_trecho CASCADE;
DROP TABLE IF EXISTS silver_passagem CASCADE;
DROP TABLE IF EXISTS silver_pagamento CASCADE;
DROP TABLE IF EXISTS silver_viagem CASCADE;

-- -----------------------------------------------------------------------------
-- silver_viagem
--   Constraint extra 1: NOT NULL em nome_orgao_superior
--   Constraint extra 2: CHECK em valor_diarias >= 0
-- -----------------------------------------------------------------------------
CREATE TABLE silver_viagem (
    id_viagem            VARCHAR(20)   PRIMARY KEY NOT NULL,
    num_proposta         VARCHAR(20),
    situacao              VARCHAR(50),
    viagem_urgente         VARCHAR(5),
    cod_orgao_superior      VARCHAR(20),
    nome_orgao_superior      VARCHAR(255)  NOT NULL,
    nome_viajante             VARCHAR(255),
    cargo                      VARCHAR(255),
    data_inicio                 DATE,
    data_fim                     DATE,
    destinos                      VARCHAR(4000),
    motivo                         VARCHAR(4000),
    valor_diarias                    DECIMAL(10,2) CHECK (valor_diarias >= 0),
    valor_passagens                    DECIMAL(10,2),
    valor_devolucao                      DECIMAL(10,2),
    valor_outros_gastos                    DECIMAL(10,2),
    valor_total                              DECIMAL(12,2),
    duracao_dias                               INT
);

-- -----------------------------------------------------------------------------
-- silver_pagamento
--   Constraint extra 1: CHECK em valor >= 0
--   Constraint extra 2: NOT NULL em tipo_pagamento
-- -----------------------------------------------------------------------------
CREATE TABLE silver_pagamento (
    id_pagamento         SERIAL        PRIMARY KEY,
    id_viagem             VARCHAR(20)   NOT NULL
                            REFERENCES silver_viagem(id_viagem),
    num_proposta           VARCHAR(20),
    nome_orgao_pagador       VARCHAR(255),
    nome_ug_pagadora           VARCHAR(255),
    tipo_pagamento                VARCHAR(50)   NOT NULL,
    valor                           DECIMAL(10,2) CHECK (valor >= 0)
);

-- -----------------------------------------------------------------------------
-- silver_passagem
--   Constraint extra 1: CHECK em valor_passagem >= 0
--   Constraint extra 2: CHECK em taxa_servico >= 0
-- -----------------------------------------------------------------------------
CREATE TABLE silver_passagem (
    id_passagem          SERIAL        PRIMARY KEY,
    id_viagem             VARCHAR(20)   NOT NULL
                            REFERENCES silver_viagem(id_viagem),
    meio_transporte         VARCHAR(50),
    pais_origem_ida           VARCHAR(60),
    uf_origem_ida               VARCHAR(40),
    cidade_origem_ida             VARCHAR(80),
    pais_destino_ida                VARCHAR(60),
    uf_destino_ida                    VARCHAR(40),
    cidade_destino_ida                  VARCHAR(80),
    valor_passagem                        DECIMAL(10,2) CHECK (valor_passagem >= 0),
    taxa_servico                            DECIMAL(10,2) CHECK (taxa_servico >= 0),
    data_emissao                              DATE
);

-- -----------------------------------------------------------------------------
-- silver_trecho
--   Constraint extra 1: CHECK em numero_diarias >= 0
--   Constraint extra 2: UNIQUE em (id_viagem, sequencia_trecho)
-- -----------------------------------------------------------------------------
CREATE TABLE silver_trecho (
    id_trecho            SERIAL        PRIMARY KEY,
    id_viagem             VARCHAR(20)   NOT NULL
                            REFERENCES silver_viagem(id_viagem),
    sequencia_trecho        INT,
    origem_data               DATE,
    origem_uf                   VARCHAR(40),
    origem_cidade                 VARCHAR(80),
    destino_data                    DATE,
    destino_uf                        VARCHAR(40),
    destino_cidade                      VARCHAR(80),
    meio_transporte                       VARCHAR(50),
    numero_diarias                          DECIMAL(10,2) CHECK (numero_diarias >= 0),
    UNIQUE (id_viagem, sequencia_trecho)
);

-- -----------------------------------------------------------------------------
-- Índices auxiliares nas FKs (boas práticas: acelera os JOINs da camada Gold)
-- -----------------------------------------------------------------------------
CREATE INDEX idx_pagamento_id_viagem ON silver_pagamento(id_viagem);
CREATE INDEX idx_passagem_id_viagem ON silver_passagem(id_viagem);
CREATE INDEX idx_trecho_id_viagem ON silver_trecho(id_viagem);

-- Fim do script.
