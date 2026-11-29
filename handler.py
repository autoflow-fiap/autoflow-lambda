import base64
import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timedelta, timezone

import bcrypt
import boto3
import jwt
from botocore.exceptions import BotoCoreError, ClientError


_DYNAMODB_TABLE = None


def _response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json"
        },
        "body": json.dumps(body),
    }


def _request_body(event):
    body = event.get("body", event)

    if isinstance(body, str):
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body).decode("utf-8")

        return json.loads(body)

    return body


def _document_digits(document):
    return re.sub(r"\D", "", str(document or ""))


def _is_valid_cpf(cpf):
    if len(cpf) != 11 or len(set(cpf)) == 1:
        return False

    first_digit = _calculate_document_digit(cpf[:9], range(10, 1, -1))
    second_digit = _calculate_document_digit(cpf[:10], range(11, 1, -1))
    return cpf[-2:] == f"{first_digit}{second_digit}"


def _is_valid_cnpj(cnpj):
    if len(cnpj) != 14 or len(set(cnpj)) == 1:
        return False

    first_digit = _calculate_document_digit(
        cnpj[:12], [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    )
    second_digit = _calculate_document_digit(
        cnpj[:13], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    )
    return cnpj[-2:] == f"{first_digit}{second_digit}"


def _calculate_document_digit(document, weights):
    total = sum(
        int(digit) * weight
        for digit, weight in zip(document, weights)
    )
    remainder = total % 11
    return 0 if remainder < 2 else 11 - remainder


def _is_valid_document(document):
    return _is_valid_cpf(document) or _is_valid_cnpj(document)


def _get_dynamodb_table():
    global _DYNAMODB_TABLE
    if _DYNAMODB_TABLE is None:
        _DYNAMODB_TABLE = boto3.resource("dynamodb").Table(
            os.environ["AUTH_DYNAMODB_TABLE"]
        )
    return _DYNAMODB_TABLE


def _find_user_by_document(cpf_cnpj):
    normalized_document = _document_digits(cpf_cnpj)
    secret = os.environ["AUTH_CPF_HMAC_SECRET"].encode("utf-8")
    digest = hmac.new(
        secret,
        normalized_document.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    response = _get_dynamodb_table().get_item(
        Key={"cpfCnpj": f"CPF#{digest}"},
        ConsistentRead=True,
    )
    item = response.get("Item")
    if not item:
        return None

    return {
        "usuario_id": item.get("userId"),
        "cpf_cnpj": normalized_document,
        "email": item.get("email"),
        "password_hash": item.get("passwordHash"),
        "role": item.get("role"),
        "status": item.get("status"),
    }


def _password_matches(password, password_hash):
    if not password_hash:
        return False

    try:
        return bcrypt.checkpw(
            password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except (ValueError, TypeError):
        return False


def _generate_token(user):
    now = datetime.now(timezone.utc)

    expires_in = int(
        os.getenv("JWT_EXPIRES_IN_SECONDS", "3600")
    )

    payload = {
        "sub": user["cpf_cnpj"],
        "role": user["role"],
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
    }

    if user.get("email"):
        payload["email"] = user["email"]

    token = jwt.encode(
        payload,
        os.environ["JWT_SECRET"],
        algorithm="HS256",
    )

    return token, expires_in


def _is_active_user(user):
    return user.get("status") == "ACTIVE"


def lambda_handler(event, context):

    try:
        payload = _request_body(event)

        if not isinstance(payload, dict):
            return _response(
                400,
                {
                    "message": "O corpo da requisição deve ser um JSON válido."
                },
            )

        cpf_cnpj = _document_digits(
            payload.get("cpf_cnpj")
        )

        senha = payload.get("senha")

    except (TypeError, ValueError, json.JSONDecodeError):
        return _response(
            400,
            {
                "message": "O corpo da requisição é inválido."
            },
        )

    if not _is_valid_document(cpf_cnpj):
        return _response(
            400,
            {
                "message": "CPF deve conter 11 dígitos ou CNPJ deve conter 14 dígitos."
            },
        )

    if not senha or not isinstance(senha, str):
        return _response(
            400,
            {
                "message": "A senha é obrigatória."
            },
        )

    try:

        user = _find_user_by_document(cpf_cnpj)

        if not user:
            return _response(
                401,
                {
                    "message": "CPF/CNPJ ou senha inválidos."
                },
            )

        if not _password_matches(senha, user.get("password_hash")):
            return _response(
                401,
                {
                    "message": "CPF/CNPJ ou senha inválidos."
                },
            )

        if not _is_active_user(user) or not user.get("role"):
            return _response(
                401,
                {
                    "message": "CPF/CNPJ ou senha inválidos."
                },
            )

        token, expires_in = _generate_token(user)

        return _response(
            200,
            {
                "token": token,
                "tokenType": "Bearer",
                "expiresIn": expires_in,
            },
        )

    except (BotoCoreError, ClientError) as error:
        print("ERRO DYNAMODB:", type(error).__name__)

        return _response(
            500,
            {
                "message": "Erro ao acessar o banco de dados."
            },
        )

    except Exception as error:

        print("ERRO INESPERADO:", type(error).__name__)

        return _response(
            500,
            {
                "message": "Erro interno."
            },
        )
