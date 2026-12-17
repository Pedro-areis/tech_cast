"""Cadastro de usuários (RF01, RF02, RF03).

Não há login de usuário: quem se cadastra recebe um link `t.me/<bot>?start=<token>` e o
vínculo do chat acontece no job do Telegram (Fase 7). E-mail e nome são dados pessoais:
nada daqui os escreve em log.
"""

import re
import secrets

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from techcast.users.models import User, UserChannel

NAME_MAX = 120
EMAIL_MAX = 254
# Validação deliberadamente simples (sem dependência de `email-validator`): algo@dominio.tld.
_EMAIL = re.compile(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)+")


class SignupError(Exception):
    """Dados de cadastro recusados; `messages` vai para o usuário, em português."""

    def __init__(self, messages: list[str]) -> None:
        super().__init__("; ".join(messages))
        self.messages = messages


def validate_signup(name: str | None, email: str | None) -> tuple[str, str]:
    """Normaliza (nome sem espaços nas pontas, e-mail em minúsculas) ou levanta `SignupError`."""
    name = (name or "").strip()
    email = (email or "").strip().lower()
    errors: list[str] = []
    if not name:
        errors.append("Informe seu nome.")
    elif len(name) > NAME_MAX:
        errors.append(f"O nome pode ter no máximo {NAME_MAX} caracteres.")
    if not email:
        errors.append("Informe seu e-mail.")
    elif len(email) > EMAIL_MAX or not _EMAIL.fullmatch(email):
        errors.append("Informe um e-mail válido.")
    if errors:
        raise SignupError(errors)
    return name, email


def register_user(session: Session, name: str | None, email: str | None) -> User:
    """Cria o usuário com um `link_token` novo. E-mail repetido (qualquer caixa) é erro.

    A checagem prévia dá a mensagem; o `UNIQUE` do banco cobre a corrida entre dois
    cadastros simultâneos.
    """
    name, email = validate_signup(name, email)
    duplicate = SignupError(["E-mail já cadastrado."])
    if session.scalar(select(User.id).where(User.email == email)) is not None:
        raise duplicate
    user = User(
        name=name,
        email=email,
        channel=UserChannel.TELEGRAM,
        link_token=secrets.token_urlsafe(24),  # 24 bytes -> 32 caracteres
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise duplicate from None
    return user
