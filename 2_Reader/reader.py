import csv
import re
import requests
import time
import random
from bs4 import BeautifulSoup

INPUT_FILE = "data/leads_raw.csv"
OUTPUT_FILE = "data/leads_raw.csv"  # sobrescreve com a coluna nova
MAX_CHARS = 1500
TIMEOUT = 8

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

# Tags que não têm conteúdo útil para o pitch
TAGS_PARA_REMOVER = [
    "script", "style", "nav", "footer", "header",
    "aside", "form", "iframe", "img", "svg",
    "button", "input", "select", "textarea"
]

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")


def extrair_contexto(url: str) -> str:
    """
    Acessa a URL e retorna o texto relevante da homepage.
    Retorna string vazia se falhar.
    """
    try:
        response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        # Remove tudo que não é conteúdo útil
        for tag in soup(TAGS_PARA_REMOVER):
            tag.decompose()

        partes = []

        # Título da página
        titulo = soup.find("title")
        if titulo:
            partes.append(titulo.get_text(strip=True))

        # Meta description — muitas empresas descrevem o negócio aqui
        meta = soup.find("meta", attrs={"name": "description"})
        if meta and meta.get("content"):
            partes.append(meta["content"].strip())

        # Headings principais
        for tag in soup.find_all(["h1", "h2"]):
            texto = tag.get_text(strip=True)
            if texto and len(texto) > 5:
                partes.append(texto)

        # Parágrafos com conteúdo real (filtra os muito curtos)
        for p in soup.find_all("p"):
            texto = p.get_text(strip=True)
            if len(texto) > 40:  # ignora parágrafos decorativos
                partes.append(texto)

        # Junta tudo com separador limpo
        contexto = " | ".join(partes)

        # Remove espaços múltiplos e quebras de linha
        contexto = " ".join(contexto.split())

        # Limita para não estourar o contexto do Claude
        return contexto[:MAX_CHARS]

    except requests.exceptions.Timeout:
        return ""
    except requests.exceptions.ConnectionError:
        return ""
    except Exception:
        return ""


def extrair_email_do_site(url: str) -> str:
    """
    Tenta extrair um email de contato do site.
    Busca na homepage e, se não encontrar, tenta /contato e /contact.
    """
    paginas = [url]
    for sufixo in ["/contato", "/contact", "/fale-conosco"]:
        paginas.append(url.rstrip("/") + sufixo)

    for pagina in paginas:
        try:
            resp = requests.get(pagina, headers=HEADERS, timeout=TIMEOUT)
            if resp.status_code != 200:
                continue

            # Busca emails no HTML bruto (pega mailto: e texto visível)
            encontrados = EMAIL_REGEX.findall(resp.text)

            # Filtra emails genéricos inúteis (imagens, tracking, etc.)
            for email in encontrados:
                email_lower = email.lower()
                if any(x in email_lower for x in ["@sentry", "@wixpress", "@example", ".png", ".jpg", "noreply", "no-reply"]):
                    continue
                return email

        except Exception:
            continue

    return ""


def enriquecer_leads(input_file: str, output_file: str):
    # Lê o CSV existente
    with open(input_file, "r", encoding="utf-8") as f:
        leads = list(csv.DictReader(f))

    if not leads:
        print("CSV vazio.")
        return

    # Garante que as colunas necessárias existem
    for lead in leads:
        if "contexto_site" not in lead:
            lead["contexto_site"] = ""
        if "email" not in lead:
            lead["email"] = ""

    total = len(leads)
    enriquecidos = 0
    emails_encontrados = 0
    sem_site = 0

    for i, lead in enumerate(leads, 1):
        # Pula quem já foi processado ou não tem site
        if lead.get("status") != "novo":
            print(f"[{i}/{total}] {lead['nome']} — pulado (status: {lead['status']})")
            continue

        site = lead.get("site", "").strip()

        if not site:
            lead["status"] = "sem_site"
            sem_site += 1
            print(f"[{i}/{total}] {lead['nome']} — sem site")
            continue

        # Garante que a URL tem protocolo
        if not site.startswith("http"):
            site = "https://" + site

        print(f"[{i}/{total}] {lead['nome']} — acessando {site}")

        contexto = extrair_contexto(site)

        if contexto:
            lead["contexto_site"] = contexto
            enriquecidos += 1
            print(f"  ✓ {len(contexto)} chars extraídos")
        else:
            lead["status"] = "sem_site"
            sem_site += 1
            print(f"  ✗ site inacessível")
            time.sleep(random.uniform(1.5, 3.5))
            continue

        # Tenta extrair email do site (só se ainda não tem)
        if not lead.get("email"):
            email = extrair_email_do_site(site)
            if email:
                lead["email"] = email
                emails_encontrados += 1
                print(f"  ✉ Email encontrado: {email}")

        # Delay entre requisições
        time.sleep(random.uniform(1.5, 3.5))

    # Salva o CSV atualizado
    fieldnames = list(leads[0].keys())
    with open(output_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(leads)

    print(f"\n✓ Enriquecimento concluído")
    print(f"  Enriquecidos:       {enriquecidos}")
    print(f"  Emails encontrados: {emails_encontrados}")
    print(f"  Sem site:           {sem_site}")
    print(f"  Total:              {total}")


if __name__ == "__main__":
    enriquecer_leads(INPUT_FILE, OUTPUT_FILE)
