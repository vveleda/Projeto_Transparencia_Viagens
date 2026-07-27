# Pipeline de Dados — Viagens a Serviço (Portal da Transparência)

Pipeline de dados ponta a ponta (ETL) que baixa, limpa, modela e analisa os
dados públicos de **Viagens a Serviço** do Governo Federal (Portal da
Transparência), usando **Python + PostgreSQL** e a **Arquitetura Medallion**
(camadas Raw, Silver e Gold).

Projeto avaliativo do módulo de Análise de Dados com Python.

---

## 1. Qual problema este projeto resolve?

O Portal da Transparência publica os dados de viagens a serviço em sua forma
**bruta**: arquivos CSV extensos, com datas no formato brasileiro (DD/MM/AAAA),
valores monetários com vírgula decimal, colunas inteiramente em texto e sem
nenhuma garantia de integridade entre as tabelas. Isso torna a análise direta
lenta, sujeita a erro e difícil de repetir.

Este projeto constrói um pipeline que:

- baixa os dados diretamente da fonte, sem intervenção manual;
- preserva o dado original intacto (camada **Raw**), para rastreabilidade e
  auditoria de qualquer transformação futura;
- limpa, tipa e relaciona os dados corretamente (camada **Silver**);
- responde perguntas de negócio reais com métricas e gráficos (camada **Gold**).

## 2. Arquitetura e tecnologias utilizadas

**Tecnologias:** Python 3, PostgreSQL, pandas, psycopg2, Jupyter Notebook,
matplotlib, gdown.

**Arquitetura Medallion:**

```mermaid
flowchart LR
    A[Google Drive<br/>.zip com 4 CSVs] -->|1_extrair.py| B[(Camada RAW<br/>VARCHAR puro)]
    B -->|2_transformar.py| C[(Camada SILVER<br/>tipado + PK/FK/constraints)]
    C -->|3_analise.ipynb| D[(Camada GOLD<br/>tabelas/views agregadas)]
    D --> E[Perguntas de negócio<br/>+ gráficos]
```

| Camada | O que é | Tabelas |
|---|---|---|
| **Raw** | Cópia fiel do CSV. Tudo `VARCHAR`, sem constraints. | `raw_viagem`, `raw_pagamento`, `raw_passagem`, `raw_trecho` |
| **Silver** | Dados tipados (`DECIMAL`, `DATE`), com `PRIMARY KEY`, `FOREIGN KEY` e constraints (`NOT NULL`, `CHECK`, `UNIQUE`). | `silver_viagem`, `silver_pagamento`, `silver_passagem`, `silver_trecho` |
| **Gold** | Métricas de negócio agregadas via `JOIN` + `GROUP BY`. | `gold_resumo_orgao` (tabela) e `vw_gold_resumo_orgao` (view) |

**Modelo relacional da camada Silver** — `silver_viagem` é a tabela "pai";
`silver_pagamento`, `silver_passagem` e `silver_trecho` referenciam
`id_viagem` via `FOREIGN KEY`:

```mermaid
erDiagram
    silver_viagem ||--o{ silver_pagamento : "possui"
    silver_viagem ||--o{ silver_passagem : "possui"
    silver_viagem ||--o{ silver_trecho : "possui"

    silver_viagem {
        varchar id_viagem PK
        varchar nome_orgao_superior
        date data_inicio
        date data_fim
        decimal valor_total
        int duracao_dias
    }
    silver_pagamento {
        int id_pagamento PK
        varchar id_viagem FK
        varchar tipo_pagamento
        decimal valor
    }
    silver_passagem {
        int id_passagem PK
        varchar id_viagem FK
        varchar meio_transporte
        decimal valor_passagem
    }
    silver_trecho {
        int id_trecho PK
        varchar id_viagem FK
        int sequencia_trecho
        varchar destino_uf
    }
```

## 3. Estrutura do repositório

```
├── 0_criar_banco.sql     # Fase 0: cria o banco e as 8 tabelas (Raw + Silver)
├── 1_extrair.py          # Fase 1: baixa o .zip, lê em blocos, carrega a camada Raw
├── 2_transformar.py      # Fase 2: Raw -> Silver (tipagem + integridade referencial)
├── 3_analise.ipynb       # Fase 3: camada Gold (perguntas de negócio + gráficos)
├── config.py             # Parâmetros do projeto + leitura do .env
├── banco.py              # Funções utilitárias de conexão com o PostgreSQL
├── requirements.txt      # Dependências do projeto
├── .env.example          # Modelo de credenciais (copiar para .env)
└── .gitignore
```

## 4. Como executar

### Pré-requisitos
- Python 3.10+
- PostgreSQL instalado e rodando localmente

### Passo a passo

```bash
# 1. Clonar o repositório e entrar na pasta
git clone <url-do-seu-repositorio>
cd <pasta-do-projeto>

# 2. Criar e ativar um ambiente virtual (recomendado)
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. Instalar as dependências
pip install -r requirements.txt

# 4. Configurar as credenciais
cp .env.example .env
# edite o .env com o usuário/senha do seu PostgreSQL local

# 5. Criar o banco e as tabelas
psql -U postgres -f 0_criar_banco.sql

# 6. Rodar a extração (Fase 1 - camada Raw)
python 1_extrair.py

# 7. Rodar a transformação (Fase 2 - camada Silver)
python 2_transformar.py

# 8. Abrir o notebook da Fase 3 (camada Gold) e executar todas as células
jupyter notebook 3_analise.ipynb
```

> **Importante:** antes do passo 6, abra `config.py` e cole o `DRIVE_FILE_ID`
> do arquivo `.zip` disponibilizado no Google Drive da disciplina.

## 5. Perguntas de negócio respondidas

**Direto na camada Silver:**
1. Quais os 3 destinos com maior custo médio por viagem?
2. Qual a viagem de maior duração e qual foi seu custo total?
3. Qual o tipo de pagamento com maior valor médio?
4. Qual o meio de transporte mais usado nos trechos?

**Usando a camada Gold:**
5. Quais os 5 órgãos com maior custo total?
6. Qual órgão pagou mais no total?
7. Qual UF de destino aparece em mais trechos?

Todas as respostas, com consulta SQL, tabela e gráfico, estão em
`3_analise.ipynb`.

## 6. Principais insights

- Um pequeno grupo de órgãos superiores concentra a maior parte do gasto
  total com viagens — o Top 5 já responde por boa parte do total, sugerindo
  onde políticas de contenção de gastos teriam mais impacto.
- Entre os tipos de pagamento, **diárias** têm valor médio maior que
  **passagens** — indício de que viagens longas (muitos dias) pesam mais no
  orçamento do que o transporte em si.
- A maioria dos trechos é feita em **veículo oficial**, não de avião — sinal
  de que grande parte das viagens a serviço é de curta distância.
- Os destinos mais frequentes são grandes centros administrativos e
  econômicos (Brasília, São Paulo, Minas Gerais, Rio de Janeiro).

## 7. Decisões de modelagem e tratamento de dados

- **`valor_total`** (`silver_viagem`) = `valor_diarias + valor_passagens +
  valor_outros_gastos - valor_devolucao` — soma dos gastos da viagem,
  descontando o que foi devolvido pelo servidor.
- **`duracao_dias`** = diferença entre `data_fim` e `data_inicio`, +1 dia
  (contagem inclusiva).
- A coluna `destinos` de `silver_viagem` é texto livre com múltiplos trechos
  concatenados (ex.: `"Brasília/DF, Recife/PE, Brasília/DF"`), então não é
  adequada para `GROUP BY` direto. Para a pergunta de custo médio por
  destino, uso o primeiro trecho de cada viagem (`silver_trecho`, menor
  `sequencia_trecho`) como destino principal.
- Ao juntar `silver_viagem` com `silver_pagamento` na camada Gold, agrego os
  pagamentos por viagem **antes** do `JOIN` (numa CTE), para evitar que o
  `valor_total` da viagem seja somado várias vezes (uma para cada pagamento
  relacionado) — um erro clássico de *fan-out* em `JOIN` + `SUM`.

## 8. Possíveis melhorias futuras

- Adicionar testes automatizados (`pytest`) para as funções de conversão de
  data e valor.
- Orquestrar o pipeline com Airflow ou um agendador simples (`cron`), em vez
  de execução manual dos 3 scripts.
- Adicionar um `Dockerfile` + `docker-compose.yml` com PostgreSQL, para
  eliminar a etapa de instalação manual do banco.
- Expandir a camada Gold com mais tabelas agregadas (ex.: por mês, por tipo
  de transporte) para dashboards mais completos.
- Trocar os `print()` de acompanhamento por `logging`, com níveis
  (INFO/WARNING/ERROR) e log em arquivo.

---

*Projeto desenvolvido como atividade avaliativa. Dados públicos, fonte:
[Portal da Transparência do Governo Federal](https://portaldatransparencia.gov.br/).*
