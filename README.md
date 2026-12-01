# LAVRAPLAN — Automatização do Plano Semanal de Lavra

Sistema web, desenvolvido em **Python e Django**, para acompanhar a execução do plano semanal de lavra de uma mina. Ele transforma o plano em um **Gantt visual**, atualizado a partir dos apontamentos diários da Operação e validados pelo Planejamento, e calcula os indicadores de aderência e cumprimento.

## O problema

O plano semanal de lavra nasce das metas mensais, que partem de premissas do orçamento: limite de capacidade de movimentação, quantidade de ROM direcionada para a UTM, capacidade da pilha de estéril, entre outras. Um dos indicadores que mede a eficiência do planejamento e da operação é a **aderência e cumprimento**: a capacidade da operação de executar o planejado, tanto em geometria quanto em movimentação.

Para atingir as metas mensais, é preciso acompanhar e controlar as atividades todos os dias. Quando esse acompanhamento é manual e pouco visual, ficam difíceis:

- identificar atrasos;
- atualizar o status das atividades;
- integrar planejamento e operação;
- reagir rapidamente aos desvios.

O LAVRAPLAN oferece uma ferramenta simples e padronizada que converte o plano semanal em um Gantt funcional, prático e atualizado a partir do que a operação realmente executou.

## Objetivos

- Representar visualmente as atividades de lavra ao longo da semana.
- Permitir a atualização rápida do andamento das atividades.
- Mostrar claramente atrasos e o avanço esperado em relação ao realizado.
- Ser de fácil utilização pela equipe de planejamento e de operação.
- Usar apenas software livre.

## Como o sistema funciona

### Perfis de usuário

| Perfil | O que faz |
|---|---|
| **Planejamento** | Cadastra, edita e arquiva atividades; replaneja datas; aprova ou devolve apontamentos; consulta relatórios e exporta CSV |
| **Operação** | Registra os apontamentos diários e corrige os que foram devolvidos |
| **Administrador** | Cria usuários e atribui os perfis pelo painel `/admin/` |

Um mesmo usuário pode ter os dois perfis. Todo usuário autenticado consulta o dashboard e os relatórios.

### Fluxo de trabalho

1. O **Planejamento** cadastra cada atividade com categoria, local, responsável, período e volume planejado em toneladas.
2. A **Operação** registra o apontamento diário: volume realizado, conclusão, status e, quando houver, a causa do desvio.
3. O **Planejamento** analisa o apontamento: aprova ou devolve (a devolução exige motivo).
4. Somente os apontamentos **aprovados** atualizam o volume realizado, o percentual e o status da atividade, e entram nos indicadores. Esses campos não são editados manualmente, o que mantém uma fonte única de verdade.

## Funcionalidades

### Gantt planejado × realizado
- Barras por atividade ao longo do período, com visões de **7, 14 e 30 dias**.
- Filtro por categoria: frente de lavra, transporte de ROM e disposição de estéril.
- Preenchimento da barra com o avanço realizado e marcador do avanço esperado para hoje.
- Cor por status: planejada, em andamento, concluída e atrasada. Uma atividade com prazo vencido e não concluída aparece como atrasada automaticamente.
- Navegação entre períodos (anterior, hoje, próximo).

### Apontamento diário
- Tela **Apontar hoje**: lista as atividades em execução na data, e a Operação lança vários volumes de uma vez. A conclusão é sugerida por (aprovado + volume do dia) ÷ planejado.
- Formulário individual com contexto da atividade: planejado total, média por dia, já aprovado, o que falta e último percentual aprovado.
- **Causa do desvio**: chuva, quebra de equipamento, falta de frente, falta de operador, aguardando liberação ou outro.
- Validações: a data deve estar dentro do período da atividade e não pode ser futura; "Concluída" exige 100%; redução do percentual exige justificativa; alerta quando o acumulado passa de 110% do planejado.

### Indicadores

As definições estão documentadas no topo de `core/indicators.py`.

- **Planejado acumulado:** volume planejado distribuído linearmente pelos dias do período.
- **Realizado acumulado:** soma dos apontamentos aprovados até a data.
- **Aderência (%)** = Σ min(realizado; planejado) ÷ Σ planejado. O limite `min` impede que o excesso de uma atividade compense o déficit de outra.
- **Cumprimento do volume (%)** = Σ realizado ÷ Σ planejado, sem limite (pode passar de 100%).
- **Curva S:** volume acumulado planejado × realizado, desenhada em SVG, sem bibliotecas externas.

### Indicadores de processo (janela de 7 dias)
- Percentual de apontamentos registrados no próprio dia.
- Tempo médio entre o registro e a validação.
- Percentual de apontamentos devolvidos.
- Pendências de validação com mais de 24 horas.
- Atividades previstas para hoje sem apontamento.

### Relatórios
- Totais por categoria e por atividade.
- Curva S e **Pareto das causas de desvio**.
- Exportação em **CSV** dos apontamentos aprovados (perfil Planejamento), compatível com o Excel e protegida contra injeção de fórmulas.

### Rastreabilidade
- **Histórico de replanejamento:** toda alteração de início ou fim de uma atividade registra o período anterior, o novo, a justificativa (obrigatória), o usuário e a data e hora. Também disponível, em modo somente leitura, no Django Admin.
- Atividades são **arquivadas**, não excluídas, e o histórico de apontamentos é preservado.
- Não é possível replanejar de modo que apontamentos existentes fiquem fora do novo período.

## Tecnologias

- Python e Django 5.2
- SQLite (desenvolvimento local)
- HTML e CSS puros, sem frameworks de interface
- Curva S e gráficos em SVG, sem dependências externas

## Como executar

Requisito: **Python 3.10 ou superior**. Comandos para Windows (PowerShell).

```powershell
git clone https://github.com/ramonemanuel270-ctrl/lavraplan.git
cd lavraplan

python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

python manage.py migrate
python manage.py setup_roles
python manage.py createsuperuser
python manage.py runserver
```

Se o PowerShell bloquear a ativação do ambiente virtual, rode antes `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`.

No Linux ou macOS, ative o ambiente com `source .venv/bin/activate`.

Acesse http://127.0.0.1:8000/ e entre com o superusuário.

### Configuração inicial dos usuários

1. Entre em http://127.0.0.1:8000/admin/ com o superusuário.
2. Em **Users**, crie um usuário para o Planejamento e outro para a Operação.
3. Em cada usuário, no campo **Groups**, selecione `Planejamento` ou `Operação` (os grupos são criados pelo `setup_roles`).
4. Faça login em janelas separadas para testar cada perfil.

### Teste rápido do fluxo

1. Como Planejamento: **Planejamento → Nova atividade**, com datas que incluam hoje e um volume planejado.
2. Como Operação: **Apontar hoje**, informe o volume e envie.
3. Como Planejamento: **Atualizações → Analisar → Aprovar**.
4. No **Dashboard**, veja o Gantt, a aderência, o cumprimento e a Curva S atualizados.

### Testes automatizados

```powershell
python manage.py test
```

### Variáveis de ambiente (opcionais)

| Variável | Uso |
|---|---|
| `DJANGO_SECRET_KEY` | Chave secreta (obrigatória fora do desenvolvimento) |
| `DJANGO_DEBUG` | `1` liga o modo de depuração; qualquer outro valor desliga |
| `DJANGO_ALLOWED_HOSTS` | Hosts permitidos, separados por vírgula |

## Endereços

| Caminho | Tela |
|---|---|
| `/` | Dashboard (Gantt, indicadores e Curva S) |
| `/planejamento/` | Lista e cadastro de atividades |
| `/planejamento/historico-replanejamento/` | Histórico de replanejamento |
| `/atualizacoes/` | Apontamentos e validação |
| `/atualizacoes/hoje/` | Apontar hoje |
| `/relatorios/` | Relatórios e exportação CSV |
| `/admin/` | Administração |

## Estrutura do projeto

```
config/      configurações do Django e rotas principais
core/        aplicação: modelos, regras, indicadores, formulários, views e testes
  indicators.py   fórmulas de aderência, cumprimento, Curva S e Pareto
templates/   páginas HTML
static/css/  estilos
manage.py
requirements.txt
```

## Limitações

- O planejado é distribuído de forma **linear** pelos dias, o que é uma simplificação. A mineradora pode adotar outra metodologia de aderência, como a geométrica ou por sequenciamento, que deve ser validada com a equipe de planejamento.
- O critério de avanço (último apontamento aprovado) deve ser validado com a equipe antes do uso com dados reais.
- É uma versão de **desenvolvimento local**. Antes de disponibilizar em rede ou produção, são necessários: HTTPS, backups, política de acesso, configuração segura das variáveis de ambiente e validação dos indicadores com a mineradora.
- Os dados são digitados pela Operação; não há integração com sistemas de despacho ou medição.

## Contexto

Projeto desenvolvido como trabalho de conclusão de curso (TCC), com foco no acompanhamento do plano semanal de lavra a partir das metas mensais.
