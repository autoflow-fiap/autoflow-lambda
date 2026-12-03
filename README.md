# Lambda de autenticação do AutoFlow

Este repositório mantém a função AWS Lambda em Python 3.12 que autentica usuários por CPF/CNPJ e emite JWT HS256. A
função consulta credenciais no DynamoDB; o backend Spring Boot valida o token e aplica autorização nas rotas de negócio.

## Papel na arquitetura

### Baseline implementada da Fase 3

`autoflow-infra` gerencia a Amazon API Gateway HTTP API v2, sua integração `AWS_PROXY` e a permissão de invocação da
Lambda. O Terraform deste repositório gerencia a função e sua execução em rede privada.

```mermaid
flowchart LR
  Browser[Navegador / Angular] -->|POST /auth/login| Gateway[API Gateway HTTP API v2]
  Gateway -->|AWS_PROXY — payload 2.0| Lambda[Lambda Python 3.12]
  Lambda -->|consulta credencial por HMAC| Dynamo[(DynamoDB)]
  Lambda -->|JWT HS256| Browser
  Browser -->|rotas de negócio + Bearer JWT| Gateway
  Gateway -->|VPC Link| ALB[ALB interno]
  ALB --> Backend[Spring Boot no EKS]
  Backend -->|valida JWT e acessa dados| DB
  DB[(RDS PostgreSQL)]
```

A função normaliza e valida CPF/CNPJ, calcula `CPF#<HMAC-SHA256>` com a chave compartilhada com o backend, consulta o
atributo de partição `cpfCnpj` no DynamoDB, verifica a senha com BCrypt e exige `status == ACTIVE`. O backend revalida
assinatura e claims e carrega o perfil atual do banco; a HTTP API não atua como JWT authorizer.

O contrato e exemplos estão no [guia OpenAPI](https://github.com/autoflow-fiap/autoflow/blob/develop/docs/openapi/README.md)
e na [coleção Postman de autenticação](https://github.com/autoflow-fiap/autoflow/blob/develop/backend/postman/autoflow-serverless-auth.postman_collection.json).
O README de [integração com API Gateway](docs/api-gateway.md) e o [catálogo de Variables e Secrets](docs/variables-and-secrets.md)
detalham a configuração.

## Decisão e especificação de autenticação

As [regras funcionais oficiais da Fase 4](https://github.com/autoflow-fiap/autoflow/blob/develop/docs/requisitos-funcionais-fase-4.md) e a [ADR-010](https://github.com/autoflow-fiap/autoflow/blob/develop/docs/adr/ADR-010-identidade-e-isolamento-filial.md) registram Atendimento como autoridade de contas, credenciais, perfis e vínculos de filial, com a Lambda reaproveitada por contrato interno autenticado com o serviço existente [autoflow-ordemservico](https://github.com/autoflow-fiap/autoflow-ordemservico). O código e acesso a dados descritos neste README permanecem a baseline implementada da Fase 3: a Lambda consulta o DynamoDB por HMAC, enquanto o backend do monólito valida o JWT e consulta seu RDS. No alvo F4, a Lambda valida identidade por contrato com Atendimento e não acessa diretamente banco de negócio; esse novo fluxo ainda não foi implementado nem validado.

A [ADR-001](docs/adr/ADR-001-autenticacao-serverless-jwt.md) registra as fronteiras de autenticação serverless e emissão
de JWT; a [RFC-001](docs/rfc/RFC-001-autenticacao-serverless-jwt.md) detalha o fluxo, alternativas, riscos e critérios de
validação. Esses documentos descrevem código e configuração versionados, não comprovam implantação ou estado atual da AWS.

## Validar e empacotar localmente

Requer Python 3.12, Terraform 1.16.5 e Bash (Git Bash ou WSL para o build do pacote):

```bash
python -m pip install -r requirements.txt
python -m unittest test_handler test_http_api -v
python -m unittest discover -s scripts -p 'test_*.py' -v
bash build.sh
terraform -chdir=infra init -backend=false -input=false
terraform -chdir=infra validate
```

`build.sh` gera o pacote ZIP; Dockerfile não se aplica a este runtime Lambda. Os comandos Terraform acima não usam backend
remoto nem acessam a AWS.

## CI/CD e ambientes

- `ci.yml` executa testes Python, auditoria de dependências, build do pacote e validação Terraform em PRs para
  `develop`/`main` e pushes para `develop`, `main` e `feature/**`.
- `pr-automatico.yaml` cria Pull Request para `develop` após push, exceto em `develop`, `main` e `feat/production-dedicated`.
- `pipeline.yml` recebe `push` e `workflow_dispatch` em `develop`/`main`. O caminho automático exige a Repository Variable
  correspondente (`AUTO_CD_ENABLED_HOMOLOG` ou `AUTO_CD_ENABLED_PRODUCTION`) igual a `true` e sucesso de `Lambda CI` para
  o mesmo SHA.
- Cada Plan publica um pacote Lambda imutável no S3 antes de gerar o Terraform Plan; isso inclui o caminho automático e
  o dispatch Plan-only (`apply=false`). Esse passo não aplica Terraform nem atualiza a função.
- Apply requer `workflow_dispatch` com `apply=true`, `TERRAFORM_APPLY_APPROVAL_CONFIGURED=true` e validação do Plan.
  `develop` seleciona `homolog`; `main` seleciona `production` e exige branch protegida. O job usa o Environment
  selecionado; configure Required reviewers e restrições de branch para proteger o deployment.
- Configure proteção de branch em `develop` e `main` para exigir Pull Request e checks de CI.

O fluxo depende dos States de VPC/EKS e RDS do mesmo ambiente, do bucket S3 configurado e da role de execução Lambda.
O state RDS também fornece o nome e ARN da tabela DynamoDB de credenciais. `autoflow-infra` configura um Gateway VPC
Endpoint para o DynamoDB nas rotas privadas; o Security Group da Lambda permite saída HTTPS. A API Gateway é provisionada pelo
root correspondente em `autoflow-infra`, na sequência descrita no
[runbook de implantação](https://github.com/autoflow-fiap/autoflow-infra/blob/develop/docs/api-gateway/runbook.md).
