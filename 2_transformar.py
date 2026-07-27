"""
2_transformar.py
-----------------
Fase 2 do pipeline (camada SILVER).

Copia os dados da camada Raw (tudo texto, "sujo") para a camada Silver
(tipado e limpo), fazendo:

    1. Conversão de texto -> DECIMAL  (ex.: "1.272,97" -> 1272.97)
    2. Conversão de texto -> DATE     (ex.: "01/03/2025" -> date(2025, 3, 1))
    3. Cálculo de colunas novas:
         - valor_total   (em silver_viagem)
         - duracao_dias  (em silver_viagem)
    4. Integridade referencial: silver_pagamento, silver_passagem e
       silver_trecho só recebem linhas cujo id_viagem exista em
       silver_viagem (senão a FK nem deixaria inserir).
    5. Remoção de duplicidades que violariam PRIMARY KEY / UNIQUE:
         - silver_viagem: id_viagem duplicado ou vazio -> descartado
           (mantemos a primeira ocorrência)
         - silver_trecho: pares (id_viagem, sequencia_trecho) repetidos
           -> descartados (mantemos a primeira ocorrência)

Ordem de execução importa: silver_viagem precisa ser criada ANTES das
outras três tabelas, pois elas dependem dela via FOREIGN KEY.
"""

import warnings
from datetime import datetime
from decimal import Decimal, InvalidOperation

import pandas as pd

import banco
from config import TAMANHO_BLOCO

# pandas avisa que psycopg2 não é um "SQLAlchemy connectable" - é apenas um
# aviso informativo (o pd.read_sql funciona normalmente com psycopg2), então
# silenciamos para manter a saída do script limpa.
warnings.filterwarnings("ignore", message="pandas only supports SQLAlchemy")

# -----------------------------------------------------------------------------
# Funções de conversão (o "coração" da limpeza de dados)
# -----------------------------------------------------------------------------
def converter_valor(texto):
    """
    Converte um valor monetário no formato brasileiro para Decimal.
    Ex.: "1.272,97" -> Decimal("1272.97") | "" / None -> None
    """
    if texto is None:
        return None
    texto = str(texto).strip()
    if texto == "" or texto.lower() in ("nan", "sem informação", "sem informacao"):
        return None
    # remove separador de milhar (.) e troca a vírgula decimal por ponto
    texto = texto.replace(".", "").replace(",", ".")
    try:
        return Decimal(texto)
    except InvalidOperation:
        return None


def converter_data(texto):
    """
    Converte uma data no formato DD/MM/AAAA para date.
    Ex.: "01/03/2025" -> date(2025, 3, 1) | "" / None -> None
    """
    if texto is None:
        return None
    texto = str(texto).strip()
    if texto == "" or texto.lower() == "nan":
        return None
    try:
        return datetime.strptime(texto, "%d/%m/%Y").date()
    except ValueError:
        return None


def texto_limpo(valor):
    """Normaliza célula de texto: NaN/None -> None, senão remove espaços nas pontas."""
    if valor is None:
        return None
    valor = str(valor).strip()
    return valor if valor != "" and valor.lower() != "nan" else None


# -----------------------------------------------------------------------------
# 1) silver_viagem  (a tabela "pai")
# -----------------------------------------------------------------------------
def transformar_viagem(conexao):
    print("[1/4] Transformando raw_viagem -> silver_viagem...")
    banco.executar(conexao, "TRUNCATE TABLE silver_viagem CASCADE;")

    sql_insert = """
        INSERT INTO silver_viagem (
            id_viagem, num_proposta, situacao, viagem_urgente,
            cod_orgao_superior, nome_orgao_superior, nome_viajante, cargo,
            data_inicio, data_fim, destinos, motivo,
            valor_diarias, valor_passagens, valor_devolucao, valor_outros_gastos,
            valor_total, duracao_dias
        ) VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
        );
    """

    ids_vistos = set()
    total_inseridas, total_descartadas = 0, 0

    for bloco in pd.read_sql(
        "SELECT id_viagem, num_proposta, situacao, viagem_urgente, "
        "cod_orgao_superior, nome_orgao_superior, nome_viajante, cargo, "
        "data_inicio, data_fim, destinos, motivo, "
        "valor_diarias, valor_passagens, valor_devolucao, valor_outros_gastos "
        "FROM raw_viagem",
        conexao,
        chunksize=TAMANHO_BLOCO,
    ):
        linhas = []
        for row in bloco.itertuples(index=False):
            id_viagem = texto_limpo(row.id_viagem)
            nome_orgao_superior = texto_limpo(row.nome_orgao_superior)

            # regras de integridade: sem PK válida ou duplicada -> descarta
            # nome_orgao_superior é NOT NULL na Silver -> sem ele, também descarta
            if not id_viagem or id_viagem in ids_vistos or not nome_orgao_superior:
                total_descartadas += 1
                continue
            ids_vistos.add(id_viagem)

            data_inicio = converter_data(row.data_inicio)
            data_fim = converter_data(row.data_fim)

            valor_diarias = converter_valor(row.valor_diarias) or Decimal("0")
            valor_passagens = converter_valor(row.valor_passagens) or Decimal("0")
            valor_devolucao = converter_valor(row.valor_devolucao) or Decimal("0")
            valor_outros = converter_valor(row.valor_outros_gastos) or Decimal("0")

            # valor_total: soma dos gastos da viagem, descontando o que foi devolvido
            valor_total = valor_diarias + valor_passagens + valor_outros - valor_devolucao

            # duracao_dias: dias corridos entre início e fim (inclusive o dia de início)
            duracao_dias = None
            if data_inicio and data_fim and data_fim >= data_inicio:
                duracao_dias = (data_fim - data_inicio).days + 1

            linhas.append((
                id_viagem, texto_limpo(row.num_proposta), texto_limpo(row.situacao),
                texto_limpo(row.viagem_urgente), texto_limpo(row.cod_orgao_superior),
                nome_orgao_superior, texto_limpo(row.nome_viajante), texto_limpo(row.cargo),
                data_inicio, data_fim, texto_limpo(row.destinos), texto_limpo(row.motivo),
                valor_diarias, valor_passagens, valor_devolucao, valor_outros,
                valor_total, duracao_dias,
            ))

        banco.inserir_em_lote(conexao, sql_insert, linhas)
        total_inseridas += len(linhas)

    print(f"    silver_viagem: {total_inseridas:,} inseridas, "
          f"{total_descartadas:,} descartadas (PK/NOT NULL inválidos).".replace(",", "."))
    return ids_vistos


# -----------------------------------------------------------------------------
# 2) silver_pagamento
# -----------------------------------------------------------------------------
def transformar_pagamento(conexao, ids_validos):
    print("[2/4] Transformando raw_pagamento -> silver_pagamento...")
    banco.executar(conexao, "TRUNCATE TABLE silver_pagamento RESTART IDENTITY;")

    sql_insert = """
        INSERT INTO silver_pagamento (
            id_viagem, num_proposta, nome_orgao_pagador, nome_ug_pagadora,
            tipo_pagamento, valor
        ) VALUES (%s, %s, %s, %s, %s, %s);
    """

    total_inseridas, total_descartadas = 0, 0
    for bloco in pd.read_sql(
        "SELECT id_viagem, num_proposta, nome_orgao_pagador, nome_ug_pagadora, "
        "tipo_pagamento, valor FROM raw_pagamento",
        conexao,
        chunksize=TAMANHO_BLOCO,
    ):
        linhas = []
        for row in bloco.itertuples(index=False):
            id_viagem = texto_limpo(row.id_viagem)
            tipo_pagamento = texto_limpo(row.tipo_pagamento)

            # integridade referencial (FK) + NOT NULL de tipo_pagamento
            if not id_viagem or id_viagem not in ids_validos or not tipo_pagamento:
                total_descartadas += 1
                continue

            linhas.append((
                id_viagem, texto_limpo(row.num_proposta),
                texto_limpo(row.nome_orgao_pagador), texto_limpo(row.nome_ug_pagadora),
                tipo_pagamento, converter_valor(row.valor),
            ))

        banco.inserir_em_lote(conexao, sql_insert, linhas)
        total_inseridas += len(linhas)

    print(f"    silver_pagamento: {total_inseridas:,} inseridas, "
          f"{total_descartadas:,} descartadas.".replace(",", "."))


# -----------------------------------------------------------------------------
# 3) silver_passagem
# -----------------------------------------------------------------------------
def transformar_passagem(conexao, ids_validos):
    print("[3/4] Transformando raw_passagem -> silver_passagem...")
    banco.executar(conexao, "TRUNCATE TABLE silver_passagem RESTART IDENTITY;")

    sql_insert = """
        INSERT INTO silver_passagem (
            id_viagem, meio_transporte, pais_origem_ida, uf_origem_ida,
            cidade_origem_ida, pais_destino_ida, uf_destino_ida, cidade_destino_ida,
            valor_passagem, taxa_servico, data_emissao
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
    """

    total_inseridas, total_descartadas = 0, 0
    for bloco in pd.read_sql(
        "SELECT id_viagem, meio_transporte, pais_origem_ida, uf_origem_ida, "
        "cidade_origem_ida, pais_destino_ida, uf_destino_ida, cidade_destino_ida, "
        "valor_passagem, taxa_servico, data_emissao FROM raw_passagem",
        conexao,
        chunksize=TAMANHO_BLOCO,
    ):
        linhas = []
        for row in bloco.itertuples(index=False):
            id_viagem = texto_limpo(row.id_viagem)
            if not id_viagem or id_viagem not in ids_validos:
                total_descartadas += 1
                continue

            linhas.append((
                id_viagem, texto_limpo(row.meio_transporte),
                texto_limpo(row.pais_origem_ida), texto_limpo(row.uf_origem_ida),
                texto_limpo(row.cidade_origem_ida), texto_limpo(row.pais_destino_ida),
                texto_limpo(row.uf_destino_ida), texto_limpo(row.cidade_destino_ida),
                converter_valor(row.valor_passagem), converter_valor(row.taxa_servico),
                converter_data(row.data_emissao),
            ))

        banco.inserir_em_lote(conexao, sql_insert, linhas)
        total_inseridas += len(linhas)

    print(f"    silver_passagem: {total_inseridas:,} inseridas, "
          f"{total_descartadas:,} descartadas.".replace(",", "."))


# -----------------------------------------------------------------------------
# 4) silver_trecho
# -----------------------------------------------------------------------------
def transformar_trecho(conexao, ids_validos):
    print("[4/4] Transformando raw_trecho -> silver_trecho...")
    banco.executar(conexao, "TRUNCATE TABLE silver_trecho RESTART IDENTITY;")

    sql_insert = """
        INSERT INTO silver_trecho (
            id_viagem, sequencia_trecho, origem_data, origem_uf, origem_cidade,
            destino_data, destino_uf, destino_cidade, meio_transporte, numero_diarias
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
    """

    pares_vistos = set()  # controla o UNIQUE (id_viagem, sequencia_trecho)
    total_inseridas, total_descartadas = 0, 0

    for bloco in pd.read_sql(
        "SELECT id_viagem, sequencia_trecho, origem_data, origem_uf, origem_cidade, "
        "destino_data, destino_uf, destino_cidade, meio_transporte, numero_diarias "
        "FROM raw_trecho",
        conexao,
        chunksize=TAMANHO_BLOCO,
    ):
        linhas = []
        for row in bloco.itertuples(index=False):
            id_viagem = texto_limpo(row.id_viagem)
            if not id_viagem or id_viagem not in ids_validos:
                total_descartadas += 1
                continue

            try:
                sequencia = int(float(row.sequencia_trecho)) if texto_limpo(row.sequencia_trecho) else None
            except (ValueError, TypeError):
                sequencia = None

            chave = (id_viagem, sequencia)
            if chave in pares_vistos:
                total_descartadas += 1
                continue
            pares_vistos.add(chave)

            linhas.append((
                id_viagem, sequencia, converter_data(row.origem_data),
                texto_limpo(row.origem_uf), texto_limpo(row.origem_cidade),
                converter_data(row.destino_data), texto_limpo(row.destino_uf),
                texto_limpo(row.destino_cidade), texto_limpo(row.meio_transporte),
                converter_valor(row.numero_diarias),
            ))

        banco.inserir_em_lote(conexao, sql_insert, linhas)
        total_inseridas += len(linhas)

    print(f"    silver_trecho: {total_inseridas:,} inseridas, "
          f"{total_descartadas:,} descartadas.".replace(",", "."))


def main():
    conexao = banco.conectar()
    try:
        # A ordem é obrigatória: viagem primeiro (é quem as outras referenciam).
        ids_validos = transformar_viagem(conexao)
        transformar_pagamento(conexao, ids_validos)
        transformar_passagem(conexao, ids_validos)
        transformar_trecho(conexao, ids_validos)
    except Exception as erro:
        print(f"[ERRO] Falha na transformação: {erro}")
        raise
    finally:
        conexao.close()

    print("\nFase 2 (transformação + camada Silver) finalizada.")


if __name__ == "__main__":
    main()
