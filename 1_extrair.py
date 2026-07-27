"""
1_extrair.py
------------
Fase 1 do pipeline (camada RAW).

O que este script faz, na ordem:
    1. Baixa o .zip do Google Drive (usando o DRIVE_FILE_ID do config.py),
       caso ele ainda não exista na pasta local "data/".
    2. Extrai os 4 CSVs de dentro do .zip.
    3. Para cada CSV, lê o arquivo em blocos (chunks) - assim não
       precisamos carregar o arquivo inteiro na memória de uma vez - e
       insere cada bloco na respectiva tabela RAW, sem alterar nenhum
       valor (a limpeza fica para a Fase 2).

Por que assim:
    - Idempotente: antes de inserir, damos TRUNCATE na tabela. Ou seja,
      rodar o script 2x seguidas não duplica nada; o resultado final é
      sempre "a tabela raw contém exatamente o que está no CSV agora".
    - Resiliente: cada etapa fica dentro de um try/except, então um erro
      em UM arquivo (ex.: falha de rede) não derruba o processo inteiro
      nem deixa a tabela pela metade.
"""

import zipfile
from pathlib import Path

import pandas as pd

import banco
from config import (
    ARQUIVOS,
    CSV_ENCODING,
    CSV_SEPARADOR,
    DRIVE_FILE_ID,
    PASTA_DADOS,
    TAMANHO_BLOCO,
)

CAMINHO_ZIP = PASTA_DADOS / "viagens_2025.zip"


# -----------------------------------------------------------------------------
# Etapa 1 - Download do arquivo no Google Drive
# -----------------------------------------------------------------------------
def baixar_zip():
    """
    Baixa o .zip do Google Drive usando a biblioteca 'gdown', apenas se
    ele ainda não estiver na pasta local (evita baixar de novo toda vez).
    """
    PASTA_DADOS.mkdir(parents=True, exist_ok=True)

    if CAMINHO_ZIP.exists():
        print(f"[1/3] Arquivo já baixado em '{CAMINHO_ZIP}'. Pulando download.")
        return

    if DRIVE_FILE_ID == "COLE_AQUI_O_ID_DO_ARQUIVO_NO_DRIVE":
        raise RuntimeError(
            "DRIVE_FILE_ID não configurado. Abra config.py e cole o ID do "
            "arquivo do Google Drive na variável DRIVE_FILE_ID."
        )

    import gdown  # import local: só é necessário nesta função

    print(f"[1/3] Baixando .zip do Google Drive (id={DRIVE_FILE_ID})...")
    gdown.download(id=DRIVE_FILE_ID, output=str(CAMINHO_ZIP), quiet=False)
    print("[1/3] Download concluído.")


# -----------------------------------------------------------------------------
# Etapa 2 - Extração do .zip
# -----------------------------------------------------------------------------
def extrair_zip():
    """Extrai todos os CSVs do .zip para a pasta de dados."""
    print("[2/3] Extraindo arquivos do .zip...")
    with zipfile.ZipFile(CAMINHO_ZIP, "r") as z:
        z.extractall(PASTA_DADOS)
    print("[2/3] Extração concluída.")


# -----------------------------------------------------------------------------
# Etapa 3 - Carga em blocos na camada RAW
# -----------------------------------------------------------------------------
def carregar_raw(nome_logico, info, conexao):
    """
    Lê um CSV em blocos de TAMANHO_BLOCO linhas e insere cada bloco na
    tabela raw correspondente, mantendo o conteúdo exatamente como está
    no arquivo original (tudo como texto).
    """
    caminho_csv = PASTA_DADOS / info["csv"]
    tabela = info["tabela_raw"]

    if not caminho_csv.exists():
        raise FileNotFoundError(f"CSV não encontrado: {caminho_csv}")

    # Idempotência: zera a tabela antes de recarregar.
    banco.executar(conexao, f"TRUNCATE TABLE {tabela};")

    # Descobre o número de colunas e monta o INSERT dinamicamente,
    # olhando o cabeçalho da tabela no próprio banco (evita hardcode
    # duplicado entre o SQL e o Python).
    cursor = conexao.cursor()
    cursor.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = %s ORDER BY ordinal_position;",
        (tabela,),
    )
    colunas = [linha[0] for linha in cursor.fetchall()]
    cursor.close()

    placeholders = ", ".join(["%s"] * len(colunas))
    sql_insert = f"INSERT INTO {tabela} ({', '.join(colunas)}) VALUES ({placeholders});"

    total_linhas = 0
    leitor = pd.read_csv(
        caminho_csv,
        sep=CSV_SEPARADOR,
        encoding=CSV_ENCODING,
        dtype=str,           # mantém tudo como texto -> camada Raw não interpreta nada
        chunksize=TAMANHO_BLOCO,
        na_filter=True,       # campos vazios viram NaN -> depois viram NULL no banco
        on_bad_lines="warn",  # não derruba o processo se uma linha vier mal formada
    )

    for bloco in leitor:
        # troca NaN por None para o psycopg2 gravar NULL corretamente
        bloco = bloco.astype(object).where(pd.notnull(bloco), None)
        linhas = [tuple(linha) for linha in bloco.itertuples(index=False, name=None)]
        banco.inserir_em_lote(conexao, sql_insert, linhas)
        total_linhas += len(linhas)
        print(f"    ...{tabela}: {total_linhas:,} linhas carregadas".replace(",", "."))

    print(f"[3/3] {tabela}: carga concluída ({total_linhas:,} linhas).".replace(",", "."))


def main():
    baixar_zip()
    extrair_zip()

    conexao = banco.conectar()
    try:
        for nome_logico, info in ARQUIVOS.items():
            try:
                print(f"\n--- Carregando '{nome_logico}' ({info['csv']}) ---")
                carregar_raw(nome_logico, info, conexao)
            except Exception as erro:
                # Resiliência: um arquivo com problema não impede os demais.
                print(f"[ERRO] Falha ao carregar '{nome_logico}': {erro}")
    finally:
        conexao.close()

    print("\nFase 1 (extração + camada Raw) finalizada.")


if __name__ == "__main__":
    main()
