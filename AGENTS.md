# Instruções para o MesaFácil

## Design-First

Use o fluxo de [design e aprovação](docs/design-workflow.md) para telas novas e mudanças visuais significativas, incluindo alterações de layout, navegação, hierarquia e interações principais. Correções técnicas pontuais que preservam a experiência visual seguem o fluxo normal.

1. Analise a tela, os requisitos funcionais, os estados e os componentes que o projeto já usa. Identifique as decisões de design, incluindo responsividade, acessibilidade e consistência.
2. Use o MCP de design para criar, por padrão, três propostas editáveis em um arquivo de trabalho: **A — Conservadora**, **B — Moderna**, **C — Experimental**. Use dados fictícios. Mostre as opções com links ou capturas, compare as diferenças e recomende uma. Se o MCP estiver indisponível, informe o bloqueio e combine um formato de revisão visual com o usuário.
3. Ajuste a proposta com base no feedback. Antes de editar a interface do produto, aguarde aprovação explícita para implementar a variante, a revisão e o escopo apresentados. Apresentar as opções, apontar uma favorita ou pedir ajustes deixa a decisão de implementar em aberto.
4. Implemente a versão aprovada com templates, componentes e tokens existentes sempre que aplicável. Preserve as regras de negócio e a arquitetura. Se a proposta exigir uma mudança arquitetural relevante, apresente o antes e o depois antes de alterar o código.
5. Execute as verificações relevantes. Compare a tela implementada com o design aprovado em celular e desktop, com capturas quando possível. Verifique navegação por teclado, foco, contraste e os estados de carregamento, vazio, sucesso e erro que se aplicam. Corrija divergências relevantes e relate a validação.
