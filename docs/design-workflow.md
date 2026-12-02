# Design-First no MesaFácil

## Referência visual do projeto

O projeto fixa Python 3.13 para deploy e Django 5.2.18 em `requirements.txt`, com Django REST Framework e PostgreSQL. As telas são renderizadas por templates Django. A navegação interna de cliente e equipe e as atualizações periódicas usam JavaScript nativo e Fetch. A interface usa Bootstrap 5.3.8 local, CSS próprio, PWA e diálogos nativos.

| Superfície | Rotas e arquivos de referência |
| --- | --- |
| Entrada | `/` e `/entrar/` em `templates/restaurante/inicio.html` e `templates/registration/login.html` |
| Cliente | `/mesa/<uuid>/` e subrotas `carrinho/`, `pedidos/` e `conta/` em `templates/restaurante/cliente.html`, `static/css/cliente.css` e `static/js/cliente.js` |
| Operação | `/cozinha/`, `/cozinha/disponibilidade/`, `/garcom/`, `/garcom/entregas/` e `/garcom/contas/` em `templates/restaurante/`, com `equipe.css`, `cozinha.js` e `garcom.js` |
| Gestão | `/admin/` e subrotas de equipe, mesas, cardápio, pedidos e relatórios em `templates/gestao/` e `static/css/gestao.css`. O admin avançado do Django usa `admin-ux.css`. |

A referência de componentes está no código. `templates/base.html` carrega os estilos comuns. `equipe_base.html` e `gestao/base.html` estruturam os painéis. `avisos.html` reutiliza a central de notificações. `static/js/app.js` concentra cartões de pedido, lista de itens, diálogos e utilidades de interface.

`static/css/style.css` define o fundo papel `#f7f5ef`, superfícies `#fffefa`, texto `#292e29`, terracota `#ae452c` e verde `#396950`. Os títulos principais usam Georgia e o corpo usa Arial/Helvetica. Botões, superfícies e formulários combinam classes Bootstrap e estilos locais. O espaçamento combina utilitários Bootstrap, medidas locais e unidades fluidas. O CSS da equipe usa 900 px e 600 px entre os pontos de mudança de layout. Ainda não há uma biblioteca de design externa vinculada a esses componentes.

A validação local usa Django, pytest e o [roteiro de navegador](VALIDACAO_NAVEGADOR.md) com Chrome e Playwright. O repositório também oferece `compose.yaml` para desenvolvimento via Docker. Antes desta preparação, nenhum MCP de design estava conectado.

## Integração de design

**Paper remoto** é o padrão. O canvas editável usa HTML e CSS, o que facilita levar os tokens do MesaFácil para o design e comparar várias propostas lado a lado. O servidor remoto está configurado no projeto e pode ser usado sem instalar o Paper Desktop. O plano gratuito anuncia 100 chamadas MCP por semana. A oferta remota está em acesso antecipado, com as mesmas cotas do servidor local durante esse período. [MCP do Paper](https://paper.design/docs/mcp) · [Planos do Paper](https://paper.design/pricing)

O **Figma remoto** é a alternativa quando já existirem bibliotecas ou arquivos de equipe no Figma. Ele oferece inspeção visual, captura de telas como camadas, Code Connect e edição nativa via `use_figma`. A edição exige acesso ao arquivo e depende do plano, do assento e do destino. No Codex desktop, a instalação recomendada é pelo plugin Figma e pelo consentimento da própria conta. O servidor local do Figma atende à inspeção e a versão remota oferece a edição de canvas. [Instalação do Figma remoto](https://developers.figma.com/docs/figma-mcp-server/remote-server-installation/) · [Edição de canvas](https://developers.figma.com/docs/figma-mcp-server/write-to-canvas/) · [Limites e permissões](https://developers.figma.com/docs/figma-mcp-server/plans-access-and-permissions/)

**Paper Desktop** é uma opção para trabalhar com o arquivo aberto no Windows. Depois de instalar e abrir o aplicativo, use o painel MCP e **Add to Codex**, que usa o comando `paper mcp`. Se alternar para o modo local, mantenha uma única configuração do Paper para evitar conflito. [Downloads](https://paper.design/downloads) · [Conexão local ao Codex](https://paper.design/docs/mcp#connect-to-codex)

### Ativar e verificar

1. O repositório declara o endpoint em `.codex/config.toml` para projetos confiáveis. Nesta instalação, o CLI exigiu a mesma entrada na configuração de usuário para reconhecê-la com `codex mcp get paper`. Essa entrada já está registrada neste computador. Em outra máquina, se o comando não a reconhecer, use `codex mcp add paper --url https://mcp.paper.design` e siga o login caso abra.
2. Execute `codex mcp login paper` caso o login ainda esteja pendente. Entre na conta Paper e autorize a conexão no navegador do próprio provedor. Confira o status de autenticação com `codex mcp list`.
3. Abra um novo chat do Codex no projeto. Crie ou abra um arquivo de design de teste no Paper e informe seu link. Peça ao Codex para listar as ferramentas que recebeu, ler os dados do arquivo, criar um quadro com texto fictício e reler ou capturar o quadro. Confirme que ele apareceu editável no arquivo escolhido.

Os endpoints remotos do Paper e do Figma responderam com HTTP 401 e desafio de autenticação a `initialize` e `tools/list` antes do login. A documentação do Paper confirma leitura e escrita e indica `get_basic_info` para identificar o arquivo. A lista de ferramentas disponíveis para a conta, as permissões e a escrita no canvas precisam do teste autenticado do passo 3. [MCP do Codex](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) · [Diagnóstico do Paper](https://paper.design/docs/support)

| Se acontecer | Como resolver |
| --- | --- |
| `paper` não aparece | Confira a entrada do Paper na configuração de usuário e abra um novo chat após o login. |
| HTTP 401 | Conclua `codex mcp login paper` e reabra o chat. |
| Arquivo errado ou sem escrita | Confira o arquivo de destino e a permissão de edição. No Desktop, abra o arquivo certo antes de pedir a verificação. |
| Cota esgotada | Confira a cota da conta e retome quando houver saldo. Preserve a versão já apresentada. |

## Da solicitação à implementação

1. **Análise.** Informe a rota, quem usa a tela, qual tarefa precisa melhorar e quais comportamentos devem ser preservados. O Codex confere o código e a tela atual, mapeia os estados e aponta decisões de design.
2. **Propostas.** Use o mesmo cenário e dados fictícios nas opções **A — Conservadora** (refina a interface), **B — Moderna** (reorganiza hierarquia e layout) e **C — Experimental** (testa outra forma de operar). Crie quadros para celular e desktop, nomeie e versione as propostas e inclua os estados que afetam a decisão. Use links de cada quadro quando disponíveis ou o link do arquivo com o nome e a captura de cada quadro. Compare as opções e explique a recomendação.
3. **Revisão e aprovação.** Para iterar, peça por exemplo “Na proposta B, aumente a leitura do número da mesa no celular”. Depois de revisar, escreva “Aprovo implementar o redesign da fila de entregas conforme a proposta B, revisão 2, para celular e desktop”. Registre no chat a revisão e o link aprovados.
4. **Implementação.** Aplique a proposta aprovada aos templates, CSS e JavaScript existentes. Preserve regras e contratos da API. Apresente antes qualquer alteração arquitetural necessária.
5. **Validação.** Rode os testes relevantes, incluindo `python manage.py check` e `python -m pytest` com o ambiente do repositório. Compare capturas nos tamanhos aprovados, navegue por teclado e confira contraste, foco, carregamento, vazio, sucesso e erro conforme a tela. Registre divergências e os ajustes feitos.

## Primeiro piloto

**Fila de entregas do salão** em `/garcom/entregas/`. A mesma tela já tem pedidos prontos e em deslocamento, tempo de espera, número de mesa, identificação de quem retirou, ações de entrega e um sino compartilhado com o restante do salão. Isso permite comparar leitura rápida, prioridade e alcance da ação no celular e no desktop com o fluxo que já existe.

> Inicie o piloto Design-First da fila de entregas do salão em `/garcom/entregas/`. Analise a tela atual e gere no Paper três propostas editáveis para celular e desktop, olhando para prioridade na fila, leitura da mesa e ação de retirada ou entrega. Mostre os links e aguarde minha aprovação para implementar.
