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
CITY = os.getenv("CIDADE", "São Paulo")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY) if ANTHROPIC_API_KEY else None


def load_prompt(niche: str) -> str:
    """
    Load the correct prompt file for the selected niche.

    First tries to find prompts/{niche}.txt. If it does not exist,
    uses the file defined in PROMPT_FILE, defaulting to prompts/3_pitcher.txt.
    """
    possible_paths = [
        os.path.join(PROMPT_DIR, f"{niche}.txt"),
        os.path.join(PROMPT_DIR, PROMPT_FILE),
    ]

    for path in possible_paths:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return f.read()

    raise FileNotFoundError(
        "Prompt not found. Tested paths: " + ", ".join(possible_paths)
    )


def build_prompt(
    template: str, company_name: str, city: str, website_context: str
) -> str:
    """
    Inject company data into the prompt template.
    """
    return (
        template.replace("{nome_empresa}", company_name)
        .replace("{cidade}", city)
        .replace("{contexto_site}", website_context)
    )


def generate_pitch(final_prompt: str) -> tuple[str, str]:
    """
    Call the Claude API and return (subject, message).
    Returns ("", "") if it fails.
    """
    if client is None:
        print("  ✗ ANTHROPIC_API_KEY not found. Check your .env file.")
        return ("", "")

    try:
        response = client.messages.create(
            model="claude-sonnet-4-5",
            max_tokens=400,
            messages=[{"role": "user", "content": final_prompt}],
        )

        text_parts = []
        for block in response.content:
            if getattr(block, "type", None) == "text":
                block_text = getattr(block, "text", "")
                if block_text:
                    text_parts.append(block_text)
        text = "\n".join(text_parts).strip()

        if not text:
            print("  ✗ API response did not return text.")
            return ("", "")

        return parse_response(text)

    except Exception as e:
        print(f"  ✗ API error: {e}")
        return ("", "")


def parse_response(text: str) -> tuple[str, str]:
    """
    Extract subject and message from the format defined in the prompt.
    Expected format:
        ASSUNTO: ...
        MENSAGEM: ...
    """
    subject = ""
    message = ""

    lines = text.split("\n")

    capturing_message = False
    message_lines = []

    for line in lines:
        if line.startswith("ASSUNTO:"):
            subject = line.replace("ASSUNTO:", "").strip()
            capturing_message = False

        elif line.startswith("MENSAGEM:"):
            rest = line.replace("MENSAGEM:", "").strip()
            if rest:
                message_lines.append(rest)
            capturing_message = True

        elif capturing_message:
            message_lines.append(line)

    message = "\n".join(message_lines).strip()

    return subject, message


def generate_pitches(input_file: str, output_file: str, niche: str, city: str):
    if not os.path.exists(input_file):
        raise FileNotFoundError(f"Input CSV not found: {input_file}")

    # Read the CSV
    with open(input_file, "r", encoding="utf-8") as f:
        leads = list(csv.DictReader(f))

    if not leads:
        print("CSV is empty.")
        return

    # Ensure required columns exist
    for lead in leads:
        if "assunto" not in lead:
            lead["assunto"] = ""
        if "pitch" not in lead:
            lead["pitch"] = ""

    # Load the niche prompt
    template = load_prompt(niche)

    total = len(leads)
    generated = 0
    skipped = 0

    for i, lead in enumerate(leads, 1):
        company_name = lead.get("nome", "").strip()

        # Only process leads with the expected status
        if lead.get("status") != "novo":
            print(
                f"[{i}/{total}] {company_name} — skipped (status: {lead.get('status', '')})"
            )
            skipped += 1
            continue

        website_context = lead.get("contexto_site", "").strip()

        if not website_context:
            print(f"[{i}/{total}] {company_name} — no context, skipped")
            skipped += 1
            continue

        print(f"[{i}/{total}] {company_name} — generating pitch...")

        final_prompt = build_prompt(template, company_name, city, website_context)
        subject, message = generate_pitch(final_prompt)

        if subject and message:
            lead["assunto"] = subject
            lead["pitch"] = message
            lead["status"] = "pitch_gerado"
            generated += 1
            print(f"  ✓ Subject: {subject[:60]}...")
        else:
            print(f"  ✗ Failed to generate pitch for {company_name}")

        # Delay between API calls
        time.sleep(random.uniform(1.0, 2.5))

    # Save the updated CSV
    fieldnames = list(leads[0].keys())

    with open(output_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(leads)

    print("\n✓ Pitches completed")
    print(f"  Generated: {generated}")
    print(f"  Skipped:   {skipped}")
    print(f"  Total:    {total}")


if __name__ == "__main__":
    generate_pitches(INPUT_FILE, OUTPUT_FILE, NICHE, CITY)
