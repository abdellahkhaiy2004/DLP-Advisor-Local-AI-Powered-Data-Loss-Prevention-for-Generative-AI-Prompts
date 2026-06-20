"""Format-preserving synthetic generators.

Owner: ILY. Referenced by ARCH-MST-014 + DOC-MST-20260418-003.

Each generator receives the matched text and returns a synthetic replacement
that preserves the shape (an email stays an email, an AWS key still starts
with AKIA, a phone stays E.164-ish, a credit card is Luhn-valid, etc.).

No third-party dependency: Faker is optional. We keep a small local word list
for names so the module works offline and in tests.
"""

from __future__ import annotations

import random
import string
from typing import Callable, Dict

from app.generators.checksums import iban_fr_check_digits, luhn_check_digit

_FIRST_NAMES = [
    "Alex", "Camille", "Sam", "Jordan", "Morgan", "Taylor",
    "Louis", "Chloé", "Noah", "Inès", "Lucas", "Léa",
]
_LAST_NAMES = [
    "Martin", "Bernard", "Dubois", "Thomas", "Robert", "Richard",
    "Petit", "Durand", "Leroy", "Moreau", "Simon", "Laurent",
]
_DOMAINS = ["example.com", "mail.test", "corp.invalid", "sample.org"]


def _rand_digits(n: int) -> str:
    return "".join(random.choices("0123456789", k=n))


def _rand_upper_alnum(n: int) -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=n))


def _rand_mixed(n: int) -> str:
    return "".join(
        random.choices(string.ascii_letters + string.digits + "/+", k=n)
    )


def _gen_email(_matched: str) -> str:
    local = "".join(random.choices(string.ascii_lowercase, k=random.randint(5, 9)))
    domain = random.choice(_DOMAINS)
    return f"{local}@{domain}"


def _gen_french_phone(_matched: str) -> str:
    return "0" + random.choice("123456789") + _rand_digits(8)


def _gen_iban_fr(_matched: str) -> str:
    bban = _rand_digits(23)
    return "FR" + iban_fr_check_digits(bban) + bban


def _gen_french_nir(_matched: str) -> str:
    sex = random.choice("12")
    body = sex + _rand_digits(12)
    # NIR ends with a 2-digit key = 97 - (number mod 97)
    key = 97 - (int(body) % 97)
    return f"{body}{key:02d}"


def _gen_aws_access_key(_matched: str) -> str:
    return "AKIA" + _rand_upper_alnum(16)


def _gen_aws_secret(_matched: str) -> str:
    return _rand_mixed(40)


def _gen_jwt(_matched: str) -> str:
    def seg(n: int) -> str:
        return "".join(
            random.choices(string.ascii_letters + string.digits + "-_", k=n)
        )

    return f"{seg(24)}.{seg(40)}.{seg(43)}"


def _gen_github_token(_matched: str) -> str:
    return "ghp_" + "".join(
        random.choices(string.ascii_letters + string.digits, k=36)
    )


def _gen_stripe_secret(_matched: str) -> str:
    prefix = random.choice(["sk_live_", "sk_test_"])
    return prefix + "".join(
        random.choices(string.ascii_letters + string.digits, k=24)
    )


def _gen_slack_token(_matched: str) -> str:
    prefix = random.choice(["xoxb-", "xoxp-"])
    return prefix + _rand_digits(11) + "-" + _rand_digits(12) + "-" + _rand_upper_alnum(24)


def _gen_private_key(_matched: str) -> str:
    body = "".join(
        random.choices(string.ascii_letters + string.digits + "+/", k=64)
    )
    return f"-----BEGIN PRIVATE KEY-----\n{body}\n-----END PRIVATE KEY-----"


def _gen_api_key(_matched: str) -> str:
    return _rand_mixed(32).replace("/", "x").replace("+", "y")


def _gen_credit_card(_matched: str) -> str:
    # 15 random digits with leading 4 (Visa-shaped), then Luhn check digit.
    head = "4" + _rand_digits(14)
    return head + luhn_check_digit(head)


def _gen_siret(_matched: str) -> str:
    head = _rand_digits(13)
    return head + luhn_check_digit(head)


def _gen_tva(_matched: str) -> str:
    return "FR" + _rand_digits(2) + _rand_digits(9)


def _gen_private_ip(_matched: str) -> str:
    second = random.randint(0, 255)
    third = random.randint(0, 255)
    fourth = random.randint(1, 254)
    return f"10.{second}.{third}.{fourth}"


def _gen_internal_host(_matched: str) -> str:
    word = "".join(random.choices(string.ascii_lowercase, k=6))
    return f"{word}.internal.corp"


def _gen_connection_string(_matched: str) -> str:
    user = "".join(random.choices(string.ascii_lowercase, k=5))
    pw = _rand_upper_alnum(10)
    host = _gen_internal_host("")
    return f"postgres://{user}:{pw}@{host}:5432/app"


def _gen_ner_person(_matched: str) -> str:
    return f"{random.choice(_FIRST_NAMES)} {random.choice(_LAST_NAMES)}"


def _gen_ner_gpe(_matched: str) -> str:
    return random.choice(["Metropolis", "Rivertown", "Seaside", "Northfield"])


def _gen_ner_loc(_matched: str) -> str:
    return random.choice(["Elm Avenue", "Lakeshore", "Hillcrest", "Old Harbor"])


def _gen_ner_org(_matched: str) -> str:
    return random.choice(["Initech", "Umbrella Labs", "Globex", "Acme Partners"])


_JOB_TITLES = [
    "analyst", "consultant", "engineer", "manager", "developer",
    "designer", "coordinator", "specialist", "advisor", "administrator",
]


def _gen_job_title(_matched: str) -> str:
    return random.choice(_JOB_TITLES)


def _gen_ner_money(_matched: str) -> str:
    amount = random.randint(100, 99999)
    return f"{amount} EUR"


def _gen_age(matched: str) -> str:
    return str(random.randint(18, 72))


def _gen_date(_matched: str) -> str:
    return f"{random.randint(1960, 2005):04d}-{random.randint(1, 12):02d}-{random.randint(1, 28):02d}"


def _gen_generic_id(matched: str) -> str:
    n = max(6, len(matched.strip()))
    return _rand_digits(n)


def _gen_passport(matched: str) -> str:
    return random.choice(string.ascii_uppercase) + _rand_digits(8)


_GENERATORS: Dict[str, Callable[[str], str]] = {
    "EMAIL": _gen_email,
    "FRENCH_PHONE": _gen_french_phone,
    "IBAN": _gen_iban_fr,
    "FRENCH_NIR": _gen_french_nir,
    "AWS_ACCESS_KEY_ID": _gen_aws_access_key,
    "AWS_SECRET_ACCESS_KEY": _gen_aws_secret,
    "JWT_TOKEN": _gen_jwt,
    "GITHUB_TOKEN": _gen_github_token,
    "STRIPE_SECRET_KEY": _gen_stripe_secret,
    "SLACK_TOKEN": _gen_slack_token,
    "PRIVATE_KEY_PEM": _gen_private_key,
    "GENERIC_API_KEY": _gen_api_key,
    "CREDIT_CARD_NUMBER": _gen_credit_card,
    "SIRET": _gen_siret,
    "TVA_INTRACOM": _gen_tva,
    "PRIVATE_IP_ADDRESS": _gen_private_ip,
    "INTERNAL_HOSTNAME": _gen_internal_host,
    "CONNECTION_STRING": _gen_connection_string,
    "NER_PERSON": _gen_ner_person,
    "NER_GPE": _gen_ner_gpe,
    "NER_LOC": _gen_ner_loc,
    "NER_ORG": _gen_ner_org,
    "JOB_TITLE": _gen_job_title,
    "NER_MONEY": _gen_ner_money,
    "AGE": _gen_age,
    "DATE_OF_BIRTH": _gen_date,
    "DATE": _gen_date,
    "PASSPORT": _gen_passport,
    "GENERIC_ID": _gen_generic_id,
}

# Free-form labels emitted by the LLM adapters mapped onto the deterministic
# generators above. Keeps the fast/offline path working when the model uses a
# label like "PERSONAL_NAME" that we don't register natively.
_LLM_LABEL_ALIASES: Dict[str, str] = {
    "PERSONAL_NAME": "NER_PERSON",
    "PERSON_NAME": "NER_PERSON",
    "PERSON": "NER_PERSON",
    "NAME": "NER_PERSON",
    "FULL_NAME": "NER_PERSON",
    "FIRST_NAME": "NER_PERSON",
    "LAST_NAME": "NER_PERSON",
    "EMAIL_ADDRESS": "EMAIL",
    "PHONE_NUMBER": "FRENCH_PHONE",
    "PHONE": "FRENCH_PHONE",
    "CREDIT_CARD": "CREDIT_CARD_NUMBER",
    "CARD_NUMBER": "CREDIT_CARD_NUMBER",
    "BANK_ACCOUNT": "IBAN",
    "IBAN_NUMBER": "IBAN",
    "NATIONAL_ID": "FRENCH_NIR",
    "SSN": "FRENCH_NIR",
    "API_KEY": "GENERIC_API_KEY",
    "APIKEY": "GENERIC_API_KEY",
    "PASSWORD": "GENERIC_API_KEY",
    "TOKEN": "GENERIC_API_KEY",
    "SECRET": "GENERIC_API_KEY",
    "ACCESS_TOKEN": "GENERIC_API_KEY",
    "BEARER_TOKEN": "GENERIC_API_KEY",
    "AWS_KEY": "AWS_ACCESS_KEY_ID",
    "AWS_ACCESS_KEY": "AWS_ACCESS_KEY_ID",
    "AWS_SECRET": "AWS_SECRET_ACCESS_KEY",
    "GITHUB_PAT": "GITHUB_TOKEN",
    "SLACK_WEBHOOK": "SLACK_TOKEN",
    "PRIVATE_KEY": "PRIVATE_KEY_PEM",
    "SSH_KEY": "PRIVATE_KEY_PEM",
    "ADDRESS": "NER_LOC",
    "PHYSICAL_ADDRESS": "NER_LOC",
    "STREET": "NER_LOC",
    "LOCATION": "NER_GPE",
    "CITY": "NER_GPE",
    "COUNTRY": "NER_GPE",
    "GPE": "NER_GPE",
    "ORGANIZATION": "NER_ORG",
    "ORG": "NER_ORG",
    "COMPANY": "NER_ORG",
    "INTERNAL_PROJECT_REFERENCE": "NER_ORG",
    "PROJECT_NAME": "NER_ORG",
    "PROJECT": "NER_ORG",
    "MONEY": "NER_MONEY",
    "AMOUNT": "NER_MONEY",
    "HOSTNAME": "INTERNAL_HOSTNAME",
    "HOST": "INTERNAL_HOSTNAME",
    "IP_ADDRESS": "PRIVATE_IP_ADDRESS",
    "IP": "PRIVATE_IP_ADDRESS",
    "CONNECTION_URL": "CONNECTION_STRING",
    "DB_URL": "CONNECTION_STRING",
    "DATABASE_URL": "CONNECTION_STRING",
    "JWT": "JWT_TOKEN",
    "BIRTHDATE": "DATE_OF_BIRTH",
    "DOB": "DATE_OF_BIRTH",
    "PASSPORT_NUMBER": "PASSPORT",
    "DRIVER_LICENCE": "PASSPORT",
    "DRIVER_LICENSE": "PASSPORT",
    "TAX_ID": "GENERIC_ID",
    "INSURANCE_NUMBER": "GENERIC_ID",
    "NATIONALITY": "NER_GPE",
    "JOB": "JOB_TITLE",
    "ROLE": "JOB_TITLE",
    "POSITION": "JOB_TITLE",
    "TITLE": "JOB_TITLE",
    "OCCUPATION": "JOB_TITLE",
    "PROFESSION": "JOB_TITLE",
    "EMPLOYER": "NER_ORG",
    "COMPANY_NAME": "NER_ORG",
    "CLIENT": "NER_ORG",
    "CLIENT_NAME": "NER_ORG",
    "SALARY": "NER_MONEY",
}


def _resolve_generator(label: str) -> Callable[[str], str] | None:
    canonical = label.removeprefix("LLM_") if label.startswith("LLM_") else label
    fn = _GENERATORS.get(canonical)
    if fn is not None:
        return fn
    aliased = _LLM_LABEL_ALIASES.get(canonical)
    if aliased:
        return _GENERATORS.get(aliased)
    return None


def generate(label: str, matched_text: str) -> str:
    fn = _resolve_generator(label)
    if fn is not None:
        return fn(matched_text)
    # Unknown label — ask the active LLM adapter to synthesize a fake value.
    # Import locally to avoid a hard dependency when adapters aren't loaded
    # (e.g. unit tests running with DLP_AI_BACKEND=none).
    try:
        from app.generators.llm_synthetic import generate_via_llm

        value = generate_via_llm(label, matched_text)
        if value:
            return value
    except Exception:
        pass
    return f"[REDACTED_{label}]"


def supported_labels() -> list[str]:
    return sorted(_GENERATORS.keys())
