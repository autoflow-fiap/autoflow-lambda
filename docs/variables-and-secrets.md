# Variables e secrets

Configure GitHub Environments separados chamados `homolog` e `production`, restritos respectivamente às branches `develop` e `main`. Plan e Apply são associados ao Environment selecionado pela branch e recebem os respectivos valores de `vars` e `secrets`. Configure Required reviewers para proteger os jobs associados ao Environment; `TERRAFORM_APPLY_APPROVAL_CONFIGURED` é um gate adicional, não substitui a proteção nativa.

Antes de promover para `main`, configure também branch protection com Pull Request obrigatório e checks de CI requeridos. Os jobs de Plan e Apply de produção exigem `github.ref_protected`; as regras do Environment protegem o deployment, mas não substituem a proteção da branch. Essa proteção externa permanece administrada fora do workflow.

O workflow `.github/workflows/ci.yml` executa CI em Pull Requests para `develop`/`main` e pushes para `develop`, `main` e `feature/**`. `pipeline.yml` recebe `push` e `workflow_dispatch` em `develop`/`main`. O caminho automático exige a Repository Variable correspondente (`AUTO_CD_ENABLED_HOMOLOG` ou `AUTO_CD_ENABLED_PRODUCTION`) igual a `true` e sucesso da CI para o mesmo SHA; executa Plan, não Apply. Apply requer dispatch com `apply=true` e `TERRAFORM_APPLY_APPROVAL_CONFIGURED=true`. PRs e branches de feature não recebem credenciais AWS nem iniciam Plan/Apply. A região é fornecida pelo Environment e validada contra os recursos. Não cadastre `AWS_LAMBDA_FUNCTION_NAME`: o nome deriva de `lambda_name` e do ambiente (`-homolog` ou `-production`).

## GitHub Actions — Secrets

| Nome | Tipo / finalidade | Onde configurar; origem | CI / CD | Exemplo seguro | Consumidor; default/ausência |
|---|---|---|---|---|---|
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` | Credenciais temporárias da mesma sessão AWS | Secrets separados em cada Environment; renovar em conjunto após expiração da sessão | Plan e Apply | Não aplicável | `.github/workflows/pipeline.yml`; obrigatórios e usados em `configure-aws-credentials`. |
| `AUTH_CPF_HMAC_SECRET` | Chave HMAC-SHA256 usada para derivar a chave de consulta pelo CPF/CNPJ | Secret separado em cada Environment; deve ser idêntico ao `AUTH_CPF_HMAC_SECRET` configurado no backend | Plan e Apply/runtime | Não aplicável | Workflow → `TF_VAR_auth_cpf_hmac_secret`; obrigatório, sensível e mínimo 32 caracteres. |
| `JWT_SECRET` | Chave HS256 usada pela Lambda para assinar JWT | Secret separado em cada Environment; deve ser igual a `AUTOFLOW_JWT_SECRET` da aplicação no mesmo ambiente | Plan e Apply/runtime | Não aplicável | Workflow → `TF_VAR_jwt_secret`; obrigatório, sem default; Terraform valida mínimo de 32 caracteres. |
| `TF_PLAN_ENCRYPTION_KEY` | Chave que cifra o artifact Terraform Plan | Secret separado em cada GitHub Environment | Plan e Apply | Não aplicável | Obrigatório no Environment; usado por OpenPGP para criptografar antes do upload e descriptografar no Apply aprovado. Não versionar nem imprimir. |

## GitHub Actions — Variables

| Nome | Finalidade | Onde; origem | CI / CD | Exemplo seguro | Consumidor; default/ausência |
|---|---|---|---|---|---|
| `AWS_REGION` | Região AWS | Variable em cada Environment; valor `us-east-1` | Plan e Apply | `us-east-1` | Workflow/provider/backend; validação local do workflow exige a região definida pelo plano. |
| `AWS_EXPECTED_ACCOUNT_ID` | Conta esperada pelo guard | Variable independente em cada Environment | Plan e Apply | ID de conta configurado fora do repositório | Validado como 12 dígitos antes da autenticação e comparado à identidade STS antes de consultar recursos ou acessar State. |
| `AWS_TERRAFORM_STATE_BUCKET` | Bucket dos states e dos pacotes imutáveis | Variable em cada Environment; deve pertencer à conta esperada | Plan e Apply | Nome do bucket configurado para aquela conta | Workflow verifica o owner do bucket; Terraform usa o backend S3 e as referências remotas do mesmo bucket. |
| `AWS_TF_STATE_KEY` | Key exclusiva do State Terraform da Lambda | Variable em cada Environment; deve identificar o State autoritativo daquele root | Plan e Apply | `homolog/<key do State Lambda>`; `production/<key do State Lambda>` | Backend do workflow; o sufixo vem da configuração externa e deve ser distinto das keys remotas. |
| `AWS_INFRA_STATE_KEY` | Key do State VPC/EKS consumido | Variable em cada Environment; deve identificar o mesmo State configurado no root de infraestrutura | Plan e Apply | `homolog/<key VPC-EKS>`; `production/<key VPC-EKS>` | Deve ser igual a `AWS_TF_STATE_KEY_INFRA` do repositório `autoflow-infra`, no mesmo Environment. |
| `AWS_RDS_STATE_KEY` | Key do State RDS consumido | Variable em cada Environment; deve identificar o mesmo State configurado no root de banco | Plan e Apply | `homolog/<key RDS>`; `production/<key RDS>` | Deve ser igual a `AWS_TF_STATE_KEY` do repositório `autoflow-db` e a `AWS_RDS_STATE_KEY` de `autoflow`, no mesmo Environment. |
| `AWS_LAMBDA_EXECUTION_ROLE_ARN` | Role de execução Lambda | Variable independente em cada Environment; role aprovada para aquela conta | Plan e Apply | ARN cadastrado externamente, sem versioná-lo | Workflow → `TF_VAR_role_arn`; exige formato de ARN de role AWS com a mesma conta de `AWS_EXPECTED_ACCOUNT_ID` e não possui default no deploy. |
| `TERRAFORM_APPLY_APPROVAL_CONFIGURED` | Guard adicional para Apply | Variable em cada Environment; `true` após configurar as proteções de deployment | Apply | `true` | Ausente ou diferente de `true` bloqueia Apply; não substitui a aprovação nativa do Environment. |
| `AUTO_CD_ENABLED_HOMOLOG` | Habilita Plan automático após CI em homologação | Variable acessível ao gate sem Environment; independente de produção | Gate de `push` em `develop` | `true` | Ausente ou diferente de `true` mantém homologação desabilitada. |
| `AUTO_CD_ENABLED_PRODUCTION` | Habilita Plan automático após CI em produção | Variable acessível ao gate sem Environment; independente de homologação | Gate de `push` em `main` | `true` | Ausente ou diferente de `true` mantém produção desabilitada. |

As credenciais e configurações AWS acima não devem ser cadastradas como Repository Variables/Secrets compartilhadas entre ambientes. As duas Variables `AUTO_CD_ENABLED_*` são a exceção não sensível usada pelo gate sem Environment: elas mantêm opt-in independente por branch, enquanto os jobs de deploy continuam associados ao Environment selecionado. Em cada Environment, configure o mesmo `AWS_EXPECTED_ACCOUNT_ID` e bucket nos repositórios cujos States são consumidos entre si. O bucket deve pertencer à conta esperada. Em contas diferentes, cada Environment usa a conta e o bucket próprios, sem compartilhar States entre contas.

## Contrato de Terraform State entre repositórios

As keys são valores externos do GitHub Environment, não caminhos fixados no workflow. Todas devem usar o prefixo do Environment (`homolog/` ou `production/`), preservar o sufixo da key autoritativa existente e ser distintas entre roots que compartilham bucket. O workflow Lambda valida o prefixo e a unicidade entre o State próprio da Lambda e os States remotos de VPC/EKS e RDS. Plan e Apply também comparam um fingerprint do Environment, conta, bucket, keys, região, função e role para impedir que o Apply selecione configuração diferente do Plan.

| Root proprietário do State | Variable de key do proprietário | Variable consumida pela Lambda | Relação exigida no mesmo Environment |
|---|---|---|---|
| VPC/EKS (`autoflow-infra`) | `AWS_TF_STATE_KEY_INFRA` | `AWS_INFRA_STATE_KEY` | Os valores devem ser idênticos. |
| RDS (`autoflow-db`) | `AWS_TF_STATE_KEY` | `AWS_RDS_STATE_KEY` | Os valores devem ser idênticos; `autoflow` também deve consumir esse mesmo valor em `AWS_RDS_STATE_KEY`. |
| Lambda (`autoflow-lambda`) | `AWS_TF_STATE_KEY` | — | State próprio, distinto dos States de VPC/EKS e RDS. |
| Aplicação (`autoflow`) | `AWS_TF_STATE_KEY` | — | State próprio da aplicação, distinto dos demais roots no bucket compartilhado. |
| API Gateway e New Relic (`autoflow-infra`) | `AWS_TF_STATE_KEY_GATEWAY`, `AWS_TF_STATE_KEY_NEWRELIC` | — | Cada root usa key própria, distinta de VPC/EKS, RDS, Lambda e aplicação quando estiverem no mesmo bucket. |

O nome do root não determina o sufixo da key nesta documentação; confirme o valor autoritativo em cada Environment e mantenha exatamente o mesmo valor nas referências remotas. A configuração atual do Terraform da Lambda usa um único `AWS_TERRAFORM_STATE_BUCKET` para seu backend e para `terraform_remote_state`, portanto esse bucket precisa conter as keys de VPC/EKS e RDS do mesmo Environment e pertencer à conta esperada.

O backend S3 e os data sources `terraform_remote_state` usam `allowed_account_ids`, derivados de `AWS_EXPECTED_ACCOUNT_ID` fornecido pelo Environment. As chamadas AWS CLI mantêm `--expected-bucket-owner`; antes do init, o workflow verifica as keys remotas VPC/EKS e RDS com `head-object --expected-bucket-owner` na conta do Environment. Esse argumento de ownership não é passado à configuração Terraform.

## Terraform inputs — `infra/variables.tf`

| Input | Tipo / finalidade | Obrigatoriedade / default | Origem/consumidor |
|---|---|---|---|
| `region` | Região AWS | Opcional; `us-east-1` | GitHub `AWS_REGION` via `TF_VAR_region`. |
| `aws_profile` | Perfil AWS local | Opcional; `null` | Credenciais do processo; workflow não injeta. |
| `aws_allowed_account_ids` | Lista de contas autorizadas | Obrigatório; sem default; valida lista não vazia e IDs de 12 dígitos | Workflow deriva do `AWS_EXPECTED_ACCOUNT_ID` selecionado pelo Environment. |
| `environment` | Nome ambiente Lambda | Opcional; `homolog`; aceita `homolog`/`production` no Terraform | `develop` define `homolog`; `main` define `production`. |
| `lambda_name` | Nome base função | Opcional; `autoflow-cpf-validator` | Terraform. |
| `auth_cpf_hmac_secret` | Chave HMAC-SHA256 para localizar credenciais no DynamoDB | Obrigatória; sem default; sensível; mínimo 32 caracteres | Secret `AUTH_CPF_HMAC_SECRET`; deve corresponder exatamente à chave configurada no backend. |
| `jwt_secret` | Segredo HS256 | Obrigatório; sem default; sensível; mínimo 32 caracteres | Secret `JWT_SECRET`. |
| `jwt_expires_in_seconds` | Duração JWT | Opcional; `3600`, deve ser > 0 | Terraform/runtime; handler tem fallback `3600`. |
| `role_arn` | Role de execução | Opcional `null` no Terraform | GitHub `AWS_LAMBDA_EXECUTION_ROLE_ARN`; obrigatório operacionalmente no workflow. |
| `terraform_state_bucket` | Bucket de states | Obrigatório; sem default | Workflow injeta o bucket do Environment selecionado; deve pertencer à conta esperada. |
| `infra_state_key`, `rds_state_key` | Keys remotas VPC/EKS e RDS | Obrigatórias, sem defaults para evitar selecionar implicitamente um State de outro ambiente | Variables `AWS_INFRA_STATE_KEY`, `AWS_RDS_STATE_KEY`; prefixadas pelo Environment, distintas e verificadas antes de Plan/Apply. |
| `lambda_package_bucket` | Bucket S3 existente dos pacotes | Obrigatório; reutiliza `AWS_TERRAFORM_STATE_BUCKET` | `aws_lambda_function.cpf_validator.s3_bucket`; exige região compatível e Versioning habilitado. |
| `lambda_package_key` | Key S3 derivada do SHA-256 hexadecimal | Obrigatório; formato `lambda-packages/sha256/<sha256>.zip` | `aws_lambda_function.cpf_validator.s3_key`. |
| `lambda_package_source_code_hash` | SHA-256 do ZIP em Base64 | Obrigatório; calculado pelo script de publicação | `aws_lambda_function.cpf_validator.source_code_hash`. |
| `lambda_package_version` | VersionId do objeto S3 | Obrigatório; recebido da publicação Plan e salvo no plan/artifact | `aws_lambda_function.cpf_validator.s3_object_version`. |

## Runtime da função e configuração local

| Nome | Tipo / finalidade | Onde configurar; origem | CI / CD | Exemplo seguro | Consumidor; default/ausência |
|---|---|---|---|---|---|
| `AUTH_DYNAMODB_TABLE` | Nome da tabela de credenciais | Terraform lê `dynamodb_users_table_name` do state RDS | CD/runtime | `autoflow-users` | Handler usa `GetItem`; chave de partição obrigatória `cpfCnpj`. |
| `AUTH_CPF_HMAC_SECRET` | Chave HMAC-SHA256 usada para gerar `CPF#<digest>` | Secret por Environment, recebido do backend | Plan, Apply e runtime | Não aplicável | Handler calcula HMAC-SHA256 sobre os dígitos normalizados e busca por `cpfCnpj`; obrigatório e deve corresponder exatamente ao segredo do backend. |
| `JWT_SECRET`, `JWT_EXPIRES_IN_SECONDS` | Variáveis de aplicação; assinatura e duração JWT | Runtime Lambda/local seguro | CI não; CD/runtime | Não aplicável; `3600` | `handler.py`; segredo obrigatório, duração default `3600`; alinhamento de segredo com backend necessário. |

O item consultado usa `cpfCnpj = "CPF#<HMAC-SHA256>"`, `passwordHash`, `role` e `status`; o handler só autentica credenciais com `status == "ACTIVE"`. A role de execução recebe uma policy inline limitada a `dynamodb:GetItem` na tabela configurada. O principal que aplica Terraform precisa poder ler e gerenciar essa policy IAM na role fornecida.

Como a Lambda permanece em subnets privadas, `autoflow-infra` associa um Gateway VPC Endpoint para DynamoDB à route table privada, sem depender de NAT. O security group associado à Lambda precisa permitir saída HTTPS (443); o `lambda_security_group` de `autoflow-db` já permite essa saída.

**Compatibilidade da tabela:** o atributo de chave de partição é `cpfCnpj` (String), compatível com a consulta da Lambda e os itens gravados pelo backend. O Terraform de `autoflow-db` substitui a tabela que usava `cpf_cnpj`; essa substituição remove os itens existentes, que precisam ser repovoados explicitamente pelo backend antes de os usuários existentes voltarem a autenticar.

`ci.yml` executa os testes estáticos sem credenciais AWS. Em cada execução do Plan — push automático habilitado ou `workflow_dispatch` com `apply=false`/`apply=true` — `pipeline.yml` constrói o ZIP e publica o pacote imutável no prefixo `lambda-packages/sha256/` do bucket daquele Environment, usando escrita condicional (`If-None-Match: *`). O helper exige Versioning, confere checksum SHA-256 e registra o `VersionId`. A publicação do pacote é uma escrita no S3, mas não executa Apply nem atualiza a função. O Plan Terraform é criptografado antes do upload; Apply é exclusivo do dispatch com `apply=true` e aprovação independente. O job verifica integridade, Environment, run, attempt, commit, pacote, checksum, `VersionId` e fingerprint antes de aplicar exatamente o mesmo Plan. O artifact é retido por um dia; não se cria bucket nem recurso de pacote no State.

O prefixo de pacotes deve permanecer fora de regras de lifecycle que expirem os objetos enquanto planos puderem aguardar aprovação. A escrita condicional evita sobrescrever uma key existente; a role de CI não deve receber `s3:DeleteObject` ou `s3:DeleteObjectVersion` nesse prefixo. Habilite Versioning no bucket antes de usar o deploy. Se o bucket exigir SSE-KMS, conceda também as permissões KMS correspondentes ao principal do workflow.

Permissões S3 mínimas a conceder ao principal usado pelos jobs Plan/Apply: `s3:GetBucketVersioning` e `s3:GetBucketLocation` no bucket; `s3:PutObject` e `s3:GetObject` no prefixo `lambda-packages/sha256/*`. `s3:GetObjectVersion` também é necessário para leitura da versão referenciada pelo VersionId. O principal que chama `UpdateFunctionCode` deve ter acesso de leitura ao objeto versionado; a role de execução da Lambda não precisa dessa permissão para iniciar a função. Se o bucket usar SSE-KMS, verifique `kms:GenerateDataKey` e `kms:Decrypt` nas policies IAM e na key policy.

`lambda_package_key` usa o SHA-256 hexadecimal do mesmo ZIP cujo hash Base64 é enviado como `lambda_package_source_code_hash`. O script valida o objeto por checksum, tamanho e VersionId tanto antes do Plan quanto antes do Apply; se houver colisão de key com conteúdo diferente, versioning desabilitado ou expiração/ausência do objeto, o pipeline falha sem prosseguir.

O `AUTH_CPF_HMAC_SECRET` da Lambda deve ser idêntico ao segredo usado pelo backend para criar os itens DynamoDB. O `JWT_SECRET` da Lambda deve ser idêntico ao `AUTOFLOW_JWT_SECRET` da aplicação no Environment correspondente. O nome da função é derivado de `lambda_name` e `environment`; não há configuração manual de nome nem dependência da conta AWS de origem.

**Fontes:** `.github/workflows/pipeline.yml`, `infra/variables.tf`, `infra/lambda.tf`, `handler.py`, `build.sh`, `README.md`.
