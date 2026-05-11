import csv
import os
import re
import smtplib
import time
import random
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(BASE_DIR)

INPUT_FILE  = os.path.join(PROJECT_DIR, "data", "leads_raw.csv")
OUTPUT_FILE = os.path.join(PROJECT_DIR, "data", "leads_raw.csv")
LOG_FILE    = os.path.join(PROJECT_DIR, "data", "envios.log")

GMAIL_USER         = os.getenv("GMAIL_USER")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")

# Limite diário de segurança — nunca ultrapassa isso
LIMITE_DIARIO = int(os.getenv("LIMITE_DIARIO", "30"))

# Delay entre envios em segundos (mínimo e máximo)
DELAY_MIN = 45
DELAY_MAX = 90

# Regex para encontrar emails em texto
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")

# ── Logger ────────────────────────────────────────────────────────────────────
def _setup_logger() -> logging.Logger:
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    logger = logging.getLogger("email_sender")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fh = logging.FileHandler(LOG_FILE, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
        logger.addHandler(fh)
    return logger

log = _setup_logger()


# ── Assinatura que vai no final de todo email ──────────────────────────────────
ASSINATURA = """
--
{nome_remetente}
{cargo}
{telefone}
"""


def validar_credenciais() -> bool:
    """Verifica se as credenciais do Gmail estão configuradas no .env."""
    if not GMAIL_USER:
        print("✗ GMAIL_USER não configurado no .env")
        return False
    if not GMAIL_APP_PASSWORD:
        print("✗ GMAIL_APP_PASSWORD não configurado no .env")
        return False
    return True


def montar_email(destinatario: str, assunto: str, mensagem: str, nome_remetente: str, cargo: str, telefone: str) -> MIMEMultipart:
    """Monta o objeto de email com cabeçalhos corretos."""
    email = MIMEMultipart("alternative")
    email["From"]    = f"{nome_remetente} <{GMAIL_USER}>"
    email["To"]      = destinatario
    email["Subject"] = assunto

    assinatura = ASSINATURA.format(
        nome_remetente=nome_remetente,
        cargo=cargo,
        telefone=telefone
    )

    corpo_completo = mensagem + "\n" + assinatura

    part = MIMEText(corpo_completo, "plain", "utf-8")
    email.attach(part)

    return email


def enviar_email(email_obj: MIMEMultipart, destinatario: str) -> bool:
    """Envia via SMTP. Retorna True se sucesso, False se falhar."""
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_USER, destinatario, email_obj.as_string())
        return True

    except smtplib.SMTPAuthenticationError:
        print("  ✗ ERRO DE AUTENTICAÇÃO — verifique GMAIL_USER e GMAIL_APP_PASSWORD no .env")
        return False

    except smtplib.SMTPRecipientsRefused:
        print(f"  ✗ Email recusado pelo servidor: {destinatario}")
        return False

    except smtplib.SMTPException as e:
        print(f"  ✗ Erro SMTP: {e}")
        return False

    except Exception as e:
        print(f"  ✗ Erro inesperado: {e}")
        return False


def extrair_email(lead: dict) -> str:
    """
    Tenta extrair o email do lead em ordem de prioridade:
    1. Campo "email" direto
    2. Busca por email no campo "contexto_site" (extraído do website)
    3. Busca por email no campo "observacoes"
    Retorna string vazia se não encontrar.
    """
    # 1. Campo direto
    email = lead.get("email", "").strip()
    if email and "@" in email:
        return email

    # 2. Tenta encontrar no contexto do site
    contexto = lead.get("contexto_site", "")
    if contexto:
        encontrados = EMAIL_REGEX.findall(contexto)
        if encontrados:
            return encontrados[0]

    # 3. Tenta encontrar nas observações
    obs = lead.get("observacoes", "")
    if obs:
        encontrados = EMAIL_REGEX.findall(obs)
        if encontrados:
            return encontrados[0]

    return ""


def disparar(
    input_file: str,
    output_file: str,
    nome_remetente: str,
    cargo: str,
    telefone: str,
    limite: int = LIMITE_DIARIO
):
    if not validar_credenciais():
        return

    if not os.path.exists(input_file):
        print(f"✗ Arquivo não encontrado: {input_file}")
        return

    # Lê o CSV
    with open(input_file, "r", encoding="utf-8") as f:
        leads = list(csv.DictReader(f))

    if not leads:
        print("CSV vazio.")
        return

    # Garante que as colunas de controle existem
    for lead in leads:
        if "data_envio" not in lead:
            lead["data_envio"] = ""
        if "erro_envio" not in lead:
            lead["erro_envio"] = ""

    total     = len(leads)
    enviados  = 0
    sem_email = 0
    erros     = 0
    pulados   = 0

    print(f"\nIniciando disparo — limite do dia: {limite} emails\n")
    log.info(f"Disparo iniciado | remetente={nome_remetente} | limite={limite}")

    for i, lead in enumerate(leads, 1):
        # Respeita o limite diário
        if enviados >= limite:
            print(f"\n⚠ Limite diário de {limite} emails atingido. Rode novamente amanhã.")
            log.warning(f"Limite diário de {limite} atingido")
            break

        nome = lead.get("nome", "").strip()

        # Só processa leads com pitch gerado
        if lead.get("status") != "pitch_gerado":
            pulados += 1
            continue

        assunto = lead.get("assunto", "").strip()
        pitch   = lead.get("pitch",   "").strip()

        if not assunto or not pitch:
            print(f"[{i}/{total}] {nome} — pitch vazio, pulado")
            pulados += 1
            continue

        email_destino = extrair_email(lead)

        if not email_destino:
            print(f"[{i}/{total}] {nome} — sem email, pulado")
            lead["status"] = "sem_email"
            sem_email += 1
            log.info(f"Sem email | {nome}")
            continue

        print(f"[{i}/{total}] {nome} → {email_destino}")

        email_obj = montar_email(
            destinatario    = email_destino,
            assunto         = assunto,
            mensagem        = pitch,
            nome_remetente  = nome_remetente,
            cargo           = cargo,
            telefone        = telefone
        )

        sucesso = enviar_email(email_obj, email_destino)

        if sucesso:
            lead["status"]     = "abordado"
            lead["data_envio"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            lead["erro_envio"] = ""
            enviados += 1
            print(f"  ✓ Enviado — {enviados}/{limite} do dia")
            log.info(f"Enviado | {nome} | {email_destino} | assunto={assunto[:50]}")

            # Salva CSV após cada envio para não perder progresso
            _salvar_csv(leads, output_file)

            # Delay aleatório entre envios
            delay = random.uniform(DELAY_MIN, DELAY_MAX)
            print(f"  ⏱ Aguardando {delay:.0f}s antes do próximo...")
            time.sleep(delay)

        else:
            lead["status"]     = "erro_envio"
            lead["erro_envio"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            erros += 1
            log.error(f"Falha no envio | {nome} | {email_destino}")

    # Salva o CSV final
    _salvar_csv(leads, output_file)

    resumo = (
        f"\n✓ Disparo concluído\n"
        f"  Enviados:   {enviados}\n"
        f"  Sem email:  {sem_email}\n"
        f"  Erros:      {erros}\n"
        f"  Pulados:    {pulados}"
    )
    print(resumo)
    log.info(f"Concluído | enviados={enviados} sem_email={sem_email} erros={erros} pulados={pulados}")


def _salvar_csv(leads: list[dict], filepath: str):
    """Salva o CSV preservando todas as colunas."""
    fieldnames = list(leads[0].keys())
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(leads)


if __name__ == "__main__":
    disparar(
        input_file     = INPUT_FILE,
        output_file    = OUTPUT_FILE,
        nome_remetente = os.getenv("NOME_REMETENTE", "Seu Nome"),
        cargo          = os.getenv("CARGO", "Consultor de Crescimento"),
        telefone       = os.getenv("TELEFONE", ""),
        limite         = LIMITE_DIARIO
    )
