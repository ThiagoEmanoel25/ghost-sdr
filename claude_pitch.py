import csv
import os
import random
import time

import anthropic
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INPUT_FILE = os.path.join(BASE_DIR, "data", "leads_raw.csv")
OUTPUT_FILE = os.path.join(BASE_DIR, "data", "leads_raw.csv")
PROMPT_DIR = os.path.join(BASE_DIR, "prompts")
PROMPT_FILE = os.getenv("PROMPT_FILE", "3_pitcher.txt")

NICHE = os.getenv("NICHE", "estetica")
CIDADE = os.getenv("CIDADE", "São Paulo")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY) if ANTHROPIC_API_KEY else None


def carregar_prompt(niche: str) -> str:
    """
    Carrega o arquivo de prompt do nicho correto.

    Primeiro tenta encontrar prompts/{niche}.txt. Se não existir,
    usa o arquivo definido em PROMPT_FILE, por padrão prompts/3_pitcher.txt.
    """
    caminhos_possiveis = [
        os.path.join(PROMPT_DIR, f"{niche}.txt"),
        os.path.join(PROMPT_DIR, PROMPT_FILE),
    ]

    for caminho in caminhos_possiveis:
        if os.path.exists(caminho):
            with open(caminho, "r", encoding="utf-8") as f:
                return f.read()

    raise FileNotFoundError(
        "Prompt não encontrado. Caminhos testados: " + ", ".join(caminhos_possiveis)
    )


def montar_prompt(template: str, nome: str, cidade: str, contexto: str) -> str:
    """
    Injeta os dados da empresa no template do prompt.
    """
    return (
        template.replace("{nome_empresa}", nome)
        .replace("{cidade}", cidade)
        .replace("{contexto_site}", contexto)
    )


def gerar_pitch(prompt_final: str) -> tuple[str, str]:
    """
    Chama a Claude API e retorna (assunto, mensagem).
    Retorna ("", "") se falhar.
    """
    if client is None:
        print("  ✗ ANTHROPIC_API_KEY não encontrada. Verifique seu arquivo .env.")
        return ("", "")

    try:
        response = client.messages.create(
            model="claude-sonnet-4-5",
            max_tokens=400,
            messages=[{"role": "user", "content": prompt_final}],
        )

        textos = []
        for bloco in response.content:
            if getattr(bloco, "type", None) == "text":
                texto_bloco = getattr(bloco, "text", "")
                if texto_bloco:
                    textos.append(texto_bloco)
        texto = "\n".join(textos).strip()

        if not texto:
            print("  ✗ Resposta da API não retornou texto.")
            return ("", "")

        return parsear_resposta(texto)

    except Exception as e:
        print(f"  ✗ Erro na API: {e}")
        return ("", "")


def parsear_resposta(texto: str) -> tuple[str, str]:
    """
    Extrai assunto e mensagem do formato definido no prompt.
    Formato esperado:
        ASSUNTO: ...
        MENSAGEM: ...
    """
    assunto = ""
    mensagem = ""

    linhas = texto.split("\n")

    capturando_mensagem = False
    linhas_mensagem = []

    for linha in linhas:
        if linha.startswith("ASSUNTO:"):
            assunto = linha.replace("ASSUNTO:", "").strip()
            capturando_mensagem = False

        elif linha.startswith("MENSAGEM:"):
            # Pega o que vier depois de "MENSAGEM:" na mesma linha
            resto = linha.replace("MENSAGEM:", "").strip()
            if resto:
                linhas_mensagem.append(resto)
            capturando_mensagem = True

        elif capturando_mensagem:
            linhas_mensagem.append(linha)

    mensagem = "\n".join(linhas_mensagem).strip()

    return assunto, mensagem


def gerar_pitches(input_file: str, output_file: str, niche: str, cidade: str):
    if not os.path.exists(input_file):
        raise FileNotFoundError(f"CSV de entrada não encontrado: {input_file}")

    # Lê o CSV
    with open(input_file, "r", encoding="utf-8") as f:
        leads = list(csv.DictReader(f))

    if not leads:
        print("CSV vazio.")
        return

    # Garante que as colunas existem
    for lead in leads:
        if "assunto" not in lead:
            lead["assunto"] = ""
        if "pitch" not in lead:
            lead["pitch"] = ""

    # Carrega o prompt do nicho
    template = carregar_prompt(niche)

    total = len(leads)
    gerados = 0
    pulados = 0

    for i, lead in enumerate(leads, 1):
        nome = lead.get("nome", "").strip()

        # Só processa quem tem contexto e está com status correto
        if lead.get("status") != "novo":
            print(f"[{i}/{total}] {nome} — pulado (status: {lead.get('status', '')})")
            pulados += 1
            continue

        contexto = lead.get("contexto_site", "").strip()

        if not contexto:
            print(f"[{i}/{total}] {nome} — sem contexto, pulado")
            pulados += 1
            continue

        print(f"[{i}/{total}] {nome} — gerando pitch...")

        prompt_final = montar_prompt(template, nome, cidade, contexto)
        assunto, mensagem = gerar_pitch(prompt_final)

        if assunto and mensagem:
            lead["assunto"] = assunto
            lead["pitch"] = mensagem
            lead["status"] = "pitch_gerado"
            gerados += 1
            print(f"  ✓ Assunto: {assunto[:60]}...")
        else:
            print(f"  ✗ Falha ao gerar pitch para {nome}")

        # Delay entre chamadas à API
        time.sleep(random.uniform(1.0, 2.5))

    # Salva o CSV atualizado
    fieldnames = list(leads[0].keys())

    with open(output_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(leads)

    print("\n✓ Pitches concluídos")
    print(f"  Gerados:  {gerados}")
    print(f"  Pulados:  {pulados}")
    print(f"  Total:    {total}")


if __name__ == "__main__":
    gerar_pitches(INPUT_FILE, OUTPUT_FILE, NICHE, CIDADE)
