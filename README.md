# MINA GANTT LIVRE — Etapa 6

Evolução da Etapa 3 (fluxo Planejamento ↔ Operação) para uso como base de TCC: indicadores com fórmula explícita, Gantt planejado × realizado por período, Curva S, relatórios com exportação CSV, arquivamento de atividades e testes automatizados.


## Novidades da Etapa 6

- **Histórico de replanejamento:** cada alteração nas datas de início/término registra período anterior, novo período, justificativa, usuário e data/hora. A justificativa é obrigatória nas alterações de período feitas pelo formulário, edição em tabela e atalhos de deslocamento.
- **Indicadores de processo (janela móvel de 7 dias):** percentual de apontamentos registrados no próprio dia, tempo médio entre registro e validação, percentual devolvido, pendências com mais de 24 horas e atividades previstas para hoje sem apontamento.
- **Fonte única para o avanço:** removida a edição manual do percentual/status pelo Planejamento. O avanço operacional exibido continua sendo alimentado pelo último apontamento aprovado. A rota antiga de edição foi mantida apenas para redirecionar e explicar a mudança.
- **Administração:** histórico de replanejamento disponível em modo somente leitura no Django Admin.

### Atenção sobre a migração

O ZIP da Etapa 5 não continha a pasta `core/migrations/`. Antes de aplicar esta etapa, verifique se sua pasta local do projeto possui migrações anteriores. **Não apague o banco `db.sqlite3` nem as migrações existentes.** Se já houver migrações, copie-as e gere uma nova migração para `ActivityReschedule` com `python manage.py makemigrations core`, depois aplique `python manage.py migrate`. Se sua instalação local não tiver migrações, faça primeiro uma cópia do banco e peça uma conferência da situação antes de executar a migração inicial, pois o banco pode já conter tabelas criadas anteriormente.

## Novidades da Etapa 5 (apontamento)

- **Apontar hoje** (`/atualizacoes/hoje/`): uma tela com todas as atividades em execução na data; a Operação preenche só o volume e envia tudo de uma vez. A conclusão é sugerida por (aprovado + volume do dia) ÷ planejado; linhas em branco e atividades já apontadas na data são ignoradas.
- **Contexto no formulário individual**: ao escolher a atividade aparecem planejado total, média/dia, já aprovado, falta e último % aprovado, com botão para usar a sugestão de conclusão.
- **Causa do desvio** (lista: chuva, quebra de equipamento, falta de frente, falta de operador, aguardando liberação, outro) e **gráfico de Pareto** em `/relatorios/`; a causa também sai no CSV.
- Regras novas: conclusão menor que a última aprovada exige justificativa; alerta quando o acumulado passa de 110% do planejado.
- Requer migração: `python manage.py makemigrations core` e `python manage.py migrate`.

## Novidades da Etapa 4

- **Indicadores** (`core/indicators.py`): planejado acumulado (distribuição linear), realizado (só apontamentos aprovados), **aderência** = Σ min(realizado; planejado) ÷ Σ planejado e **cumprimento** = Σ realizado ÷ Σ planejado. As fórmulas estão documentadas no topo do arquivo.
- **Gantt** com navegação (7/14/30 dias), filtro por categoria, barra planejada, preenchimento de avanço e marcador de avanço esperado.
- **Curva S** (acumulado planejado × realizado) em SVG, sem bibliotecas externas.
- **Relatórios** (`/relatorios/`): por categoria e por atividade; exportação CSV dos apontamentos aprovados (perfil Planejamento).
- **Atividades são arquivadas, não excluídas**: o histórico de apontamentos é preservado.
- Progresso, status e volume realizado da atividade deixam de ser editáveis à mão: vêm dos apontamentos aprovados.
- Novas validações: sem data futura; 'Concluída' exige 100%; devolução exige justificativa.
- `SECRET_KEY`, `DEBUG` e `ALLOWED_HOSTS` podem vir de variáveis de ambiente (`DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`).
- Correção: decimais com vírgula (pt-BR) quebravam o posicionamento das barras do Gantt.

## Testes

```powershell
python manage.py test
```

**Importante:** como há um campo novo (`Activity.is_active`), rode `python manage.py makemigrations core` e `python manage.py migrate` antes de usar. Os dados existentes são mantidos.

## Atualização sem perder os dados da Etapa 2

1. Faça uma cópia de segurança do arquivo `db.sqlite3` (se existir).
2. Extraia esta versão e copie os arquivos para a pasta do projeto que você já utiliza, substituindo os arquivos de código.
3. **Não apague nem substitua** seu arquivo `db.sqlite3` nem a pasta `.venv`.
4. Abra a pasta do projeto no VS Code e ative seu ambiente virtual.

No PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py makemigrations core
python manage.py migrate
python manage.py setup_roles
python manage.py runserver
```

Use `python` nos comandos acima. O launcher `py` é uma alternativa apenas se estiver instalado e reconhecido no seu Windows. Se `python` não for reconhecido, reinstale o Python marcando **Add Python to PATH** e reabra o VS Code.

Acesse http://127.0.0.1:8000/ . O sistema solicitará login.

## Configuração inicial dos usuários

1. Se ainda não existir um administrador, execute `python manage.py createsuperuser`.
2. Entre em http://127.0.0.1:8000/admin/ com o superusuário.
3. Em **Users**, crie um usuário para a equipe de Planejamento e outro para a equipe de Operação.
4. Em **Groups**, os grupos `Planejamento` e `Operação` já estarão disponíveis após `setup_roles`.
5. Associe cada usuário ao grupo correspondente. Para os usuários comuns, não é necessário marcar `Staff status`.
6. Salve e faça login em uma janela separada para testar cada perfil.

## Fluxo de trabalho

- **Planejamento:** cadastra, edita e exclui atividades; consulta todos os apontamentos; aprova ou devolve registros para ajuste.
- **Operação:** consulta atividades e registra apontamentos diários com data, volume realizado, percentual, status e ocorrências.
- **Integração:** apontamentos aprovados atualizam o volume realizado, percentual e status da atividade. Apontamentos pendentes ou devolvidos não alteram os indicadores operacionais.
- **Usuário com os dois grupos:** pode registrar apontamentos e também analisá-los.

## Regras e limites desta versão

- A data do apontamento deve estar dentro do período planejado da atividade.
- O volume realizado da atividade é recalculado pela soma dos apontamentos aprovados.
- O percentual e o status da atividade passam a refletir o último apontamento aprovado. O planejamento deve validar esse critério com a equipe antes de usar dados reais.
- A aderência é calculada por volume com distribuição linear do planejado; isso é uma simplificação. A mineradora pode usar outra metodologia (por exemplo, aderência geométrica ou por sequenciamento), que deve ser validada com a equipe.
- Esta é uma versão de desenvolvimento local. Antes de disponibilizar em rede ou produção, é necessário configurar segurança, backups, HTTPS, política de acesso e validar os indicadores com a mineradora.

## Tecnologias

- Python e Django
- SQLite para desenvolvimento local
- HTML e CSS

## Endereços
- Histórico de replanejamento: `/planejamento/historico-replanejamento/`

- Dashboard: `/`
- Relatórios: `/relatorios/`
- Planejamento: `/planejamento/`
- Atualizações: `/atualizacoes/`
- Administração: `/admin/`
