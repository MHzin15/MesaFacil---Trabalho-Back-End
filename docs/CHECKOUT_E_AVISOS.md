# Checkout e avisos da equipe

Aplique as migrações com `python manage.py migrate` após instalar `requirements.txt`. A migração preserva as contas anteriores como simulações. A equipe pode registrar recebimento em maquininha de qualquer marca ou em dinheiro. Esse registro pressupõe que o caixa já conferiu o valor recebido.

## Checkout Pro no celular

1. Configure uma aplicação Checkout Pro e um endereço HTTPS público para a instância. Use uma conta vendedora e um comprador de teste distintos para o ensaio. Preencha no ambiente do servidor `PUBLIC_BASE_URL`, `MP_ACCESS_TOKEN`, `MP_COLLECTOR_ID` (ID numérico da conta vendedora) e `MP_WEBHOOK_SECRET` (assinatura secreta do webhook). Mantenha `MP_PRODUCAO=False` durante os testes.
2. Na aplicação do Mercado Pago, configure o tópico **Pagamentos** para `https://SEU-DOMINIO/api/pagamentos/mercadopago/webhook/` no ambiente correspondente. Habilite Pix na conta vendedora para oferecê-lo no checkout. Os dados de cartão são preenchidos diretamente no Mercado Pago.
3. Faça um pedido com observação. Inicie o preparo, marque pronto, retire e confirme a entrega. No celular, abra **Minha conta → Pagar com Pix ou cartão**. Confirme o total e conclua a compra com os dados do comprador de teste. Se o webhook de teste não chegar, abra a comanda pelo salão e toque em **Consultar pagamento online**. Essa ação busca a transação no Mercado Pago e aplica as mesmas conferências da notificação. A tela de retorno acompanha o estado registrado pelo servidor. Confira a origem no histórico do gestor.
4. Ao receber o webhook, o sistema valida a assinatura e consulta a transação. O pagamento aprovado da conta correta encerra o atendimento. Recusa ou desistência permitem voltar ao checkout. Enquanto uma cobrança pode ser paga, o caixa mantém a conta reservada. A preferência vale 30 minutos. Após o vencimento e um minuto de tolerância, **Consultar pagamento online** consulta a preferência e as transações antes de liberar outra forma de pagamento. Um Pix já em processamento pode precisar de mais tempo.
5. Valor divergente, segunda aprovação ou estorno aparecem em **Gestão → Recebimentos → Transações para conferir** com a referência do provedor. Confira o extrato do vendedor antes de qualquer ajuste. O sistema não emite devolução automática. Recebimentos confirmados pela equipe e pagamentos online de produção entram nos totais. Compras de teste e simulações anteriores continuam identificadas no histórico e no CSV.
6. Para operar em produção, use as credenciais e a assinatura da aplicação de produção do restaurante, confirme o ID do recebedor e habilite `MP_PRODUCAO=True`. Sem as credenciais configuradas, o fechamento presencial continua disponível.

Fontes: [checkout](https://www.mercadopago.com.br/developers/pt/docs/checkout-pro-preferences/create-payment-preference), [webhook](https://www.mercadopago.com.br/developers/pt/docs/checkout-pro-preferences/payment-notifications) e [compras de teste](https://www.mercadopago.com.br/developers/pt/docs/checkout-pro-preferences/integration-test/test-purchases).

## Notificações

O sino nos painéis de cozinha, salão e gestão mostra ações pendentes e os últimos 50 eventos visíveis para o perfil. Abrir ou dispensar um aviso mantém a ação pendente. Na retirada compartilhada, a primeira confirmação ganha. A entrega fica com quem retirou ou pode ser assumida pelo gestor. O som é habilitado por aparelho com uma interação no sino. O painel aberto usa as atualizações periódicas existentes.

Para receber avisos na tela bloqueada:

1. Gere um par VAPID uma vez em uma pasta privada fora do repositório com `vapid --gen`. Use `vapid --applicationServerKey` nessa pasta para obter a chave pública. Configure `VAPID_PUBLIC_KEY` com esse valor, `VAPID_PRIVATE_KEY` com o caminho protegido do arquivo PEM no servidor e `VAPID_SUBJECT` com um contato `mailto:` do responsável. Preserve as chaves entre publicações.
2. O script de start do Render inicia o entregador quando configurado. No Docker Compose, com a chave privada acessível dentro do contêiner, execute `docker compose exec -d web python manage.py enviar_avisos` após subir o serviço. Em outros ambientes, mantenha `python manage.py enviar_avisos` ativo junto ao servidor. As entregas aguardam no PostgreSQL. Um serviço suspenso não consegue entregar enquanto estiver dormindo.
3. Em HTTPS, entre como funcionário, abra o sino e toque em **Ativar avisos no aparelho**. No iPhone compatível, primeiro adicione o aplicativo à Tela de Início. Permissão, som e modo Foco dependem do aparelho. Ao sair da conta, o servidor remove a inscrição dessa sessão.
4. Ensaie com um segundo garçom. Bloqueie um aparelho, deixe o outro aberto e marque o pedido como pronto na cozinha. Verifique aviso, retirada única e confirmação de entrega. Abra o pedido na gestão e confira os tempos. Em **Recebimentos**, o filtro por período também mostra as medianas com o número de pedidos medidos.
