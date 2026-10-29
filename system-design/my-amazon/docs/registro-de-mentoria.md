# My Amazon — Registro de mentoria e decisões de system design

## Contexto e como usar este registro

Registro da conversa de mentoria até 20/10/2026. O objetivo do projeto é estudar system design construindo um sistema de comércio eletrônico em .NET. O estudante já conhece C#/.NET, APIs HTTP e bancos relacionais; a mentoria se concentra nas decisões de arquitetura, nos tradeoffs e no tratamento de falhas.

Este documento registra as perguntas, trechos das respostas originais e os ajustes discutidos. As respostas técnicas estão em português; os trechos originais preservam o idioma em que foram escritos. Uma escolha de negócio diferente não é automaticamente um erro: quando houver alternativas válidas, o texto explica por que uma foi recomendada para este projeto.

Os rótulos usados são:

- **Consolidado:** entendimento estabelecido durante a conversa.
- **Proposta inicial:** recomendação apresentada, ainda sujeita à definição dos contratos e da implementação.
- **Em aberto:** pergunta sem resposta ou detalhe que ainda não foi escolhido.

Nenhum mecanismo descrito aqui foi implementado ou validado em código até este registro.

## Resumo das decisões

| Tema | Direção atual | Situação |
|---|---|---|
| Arquitetura | Monólito modular em .NET, com API, Catalog, Orders, Inventory e Payments | Direção do projeto |
| Dono do estoque | Inventory controla quantidades, reservas e liberações | Consolidado |
| Disputa por estoque | Usar versão do estoque para controle otimista de concorrência | Consolidado |
| Garantia de reserva | Reservar apenas quantidades disponíveis, com prazo de expiração | Proposta inicial adotada na discussão |
| Persistência da reserva | Alteração do saldo e criação da reserva na mesma transação local | Consolidado |
| Repetição de chamadas | Persistir uma identidade de operação e impedir duplicatas no banco | Consolidado |
| Identificadores | OrderId identifica o pedido; ReservationRequestId identifica uma tentativa de reserva | Consolidado |
| Reserva expirada | Preservar o histórico; nova tentativa usa outro identificador e verifica estoque novamente | Consolidado |
| Pagamento com timeout | Tratar o resultado como desconhecido até sua reconciliação | Consolidado |
| Estados e integração | Separar os ciclos de pedido e pagamento; detalhar contratos e transições | Proposta inicial / em aberto |

Responsabilidades sugeridas para os módulos:

- **API:** hospedar a aplicação, configurar os módulos e expor endpoints.
- **Catalog:** descrições e preços dos produtos; informações de disponibilidade para navegação precisam vir de Inventory ou de uma projeção, sem transferir a autoridade sobre o estoque.
- **Inventory:** saldo físico, quantidade reservada, validade, liberação e consumo das reservas.
- **Orders:** itens, preços registrados no momento da compra e ciclo de vida do pedido; a coordenação do checkout ainda precisa ser detalhada.
- **Payments:** tentativas, resultados e eventuais anulações ou estornos de pagamento.

Projetos separados, por si só, não garantem modularidade. A proposta é que cada módulo possua seus dados e regras e exponha contratos explícitos. Um banco compartilhado foi sugerido como ponto de partida; o banco e a organização física dos dados ainda não foram escolhidos.

## Perguntas, respostas e ajustes

### 1. Quem decide qual cliente consegue reservar a última unidade?

**Pergunta:** duas pessoas tentam comprar simultaneamente a última unidade de um produto. Qual módulo controla essa disputa e como impede duas reservas incompatíveis?

**Sua resposta:** “Inventory. Ele deveria detectar que já existe uma reserva para um determinado item. [...] colocar um sistema com consistência alta, impediria isso.”

**Avaliação:** correta sobre a responsabilidade de Inventory; precisava detalhar a garantia de concorrência.

**Resposta ajustada:** verificar apenas a existência de uma reserva não basta, pois um produto com várias unidades pode admitir várias reservas. É necessário verificar as quantidades e proteger a verificação e a alteração em conjunto no banco. A regra inicial é que a quantidade disponível nunca fique negativa.

No modelo didático discutido:

```text
Available = OnHand - Reserved
Available >= 0
```

Esses nomes representam saldo físico e saldo reservado. As regras para venda definitiva, expiração e liberação precisam manter essa relação. O modelo completo de movimentação ainda será definido.

### 2. Podemos deixar os dois clientes pagarem e dar o produto a quem pagar primeiro?

**Sua proposta:** “deixar ambos os usuários reservarem o item, seguirem pra pagamento e o primeiro que conseguir pagar, ganha a corrida. [...] Orders seria o responsável por fazer o cancelamento”.

**Avaliação:** alternativa de negócio possível, mas com consequências que faltavam considerar. Não é apenas uma escolha de mecanismo de concorrência.

**Resposta ajustada:** nessa alternativa, a chamada reserva não garante a unidade. Os dois pagamentos podem ser aprovados antes que os resultados sejam processados. Cancelar um pedido não desfaz uma cobrança: Payments precisaria anular a autorização ou executar um estorno, conforme o estágio do pagamento. A escolha de quem fica com o item também exige uma decisão atômica.

**Direção recomendada para o início:** garantir a quantidade ao reservar e limitar a validade da reserva. O experimento de disputar o item no pagamento pode ser feito posteriormente como outra política de negócio.

### 3. Quais estados o pedido deve ter?

**Sua resposta:** “The first status is pending [...] waiting payments, payment sucessfully and confirmed. [...] cancelled.”

**Avaliação:** identificou etapas relevantes; precisava separar o ciclo do pedido do ciclo de uma tentativa de pagamento.

**Proposta ajustada:**

| Entidade | Estados inicialmente sugeridos |
|---|---|
| Pedido | Pending, AwaitingPayment, Confirmed, Cancelled |
| Tentativa de pagamento | Pending, Processing, Succeeded, Failed, Unknown |

Os estados das duas entidades não têm correspondência obrigatória. Por exemplo, um pedido pode continuar em AwaitingPayment enquanto uma tentativa de pagamento está Unknown.

A definição sugerida para Confirmed é: pagamento aprovado e reserva convertida em alocação definitiva do estoque. PaymentSuccessful só precisa existir como estado separado em Orders se representar uma etapa com comportamento próprio. As transições, os estados de compensação e a ordem exata das operações ainda estão em aberto.

### 4. O que fazer quando o pagamento falha ou sofre timeout?

**Sua resposta:** “When payment fails, the stock needs to remove reservation. We need be careful with timeouts, because it doesn't mean all failed. putting a retry policy is good”.

**Avaliação:** correta ao reconhecer a ambiguidade do timeout. A liberação e os retries precisavam de condições mais precisas.

**Resposta ajustada:**

- Uma falha definitiva, acompanhada da decisão de cancelar o pedido, deve levar à liberação da reserva por Inventory.
- Se permitirmos outra tentativa de pagamento, precisamos decidir se e por quanto tempo a reserva continua válida.
- Um timeout indica que não sabemos o resultado. A cobrança pode ter sido concluída mesmo sem recebermos a resposta.
- Repetir a mesma operação de pagamento exige uma identidade estável e suporte à idempotência no provedor. A identidade deve ser persistida antes da chamada externa.
- Consultas ao provedor ou notificações permitem reconciliar o resultado. Uma política de retry, sozinha, não garante que uma cobrança não será duplicada.

**Em aberto:** política de retry, integração com o provedor simulado, notificações, reconciliação e tratamento de pagamento aprovado após a expiração da reserva.

### 5. Como impedir que duas atualizações usem o mesmo saldo antigo?

**Sua resposta:** “implementar um token [...] quando alguém faz um select, retorno esse token [...] toda atualização precisa passar esse token. a query só é aceita se o token for igual”.

**Avaliação:** descreveu corretamente o controle otimista de concorrência com uma versão.

**Precisões discutidas:**

- A versão pertence ao registro de estoque dentro de Inventory. Alterar a descrição em Catalog não precisa invalidar uma reserva.
- A comparação da versão acontece no WHERE do UPDATE, junto da alteração. Comparar somente no código e depois atualizar deixaria uma janela de concorrência.
- Uma atualização com versão antiga pode afetar zero linhas; isso é um conflito a ser tratado, não necessariamente uma rejeição de sintaxe da consulta.
- Após consultar novamente, é necessário reavaliar a regra de disponibilidade. Se o estoque acabou, repetir a operação deve resultar em estoque insuficiente.
- A versão pode permanecer dentro de Inventory; não é obrigatório expô-la ao cliente HTTP.

### 6. Como funciona o bloqueio pessimista?

**Sua pergunta:** “acho que preciso saber do lock pessimista, pra refrescar meu conhecimento”.

**Explicação:** no controle otimista, lemos sem adquirir antecipadamente um bloqueio que proteja toda a sequência e detectamos conflito ao atualizar. No pessimista, adquirimos um bloqueio antes de ler e alterar o registro, mantendo-o durante a transação.

| Estratégia | Consequência principal |
|---|---|
| Otimista | Conflitos exigem reavaliar ou repetir a operação |
| Pessimista | Operações incompatíveis podem esperar; podem ocorrer deadlocks |

Controle otimista não significa que o banco nunca usa bloqueios: o próprio UPDATE pode adquiri-los. No exemplo pessimista com PostgreSQL, SELECT FOR UPDATE bloqueia alterações e outros bloqueios incompatíveis na linha até o fim da transação; leituras comuns ainda podem ocorrer.

**Regra discutida:** a transação de estoque deve ser curta. Primeiro persistimos a reserva e terminamos a transação; depois aguardamos o pagamento. O registro de reserva tem duração de negócio, enquanto o bloqueio do banco dura a transação.

**Escolha atual:** seguir com controle otimista. PostgreSQL foi usado apenas para ilustrar a alternativa pessimista; não houve escolha de banco.

### 7. E se a reserva foi concluída, mas a resposta HTTP se perdeu?

**Pergunta:** o cliente repete a chamada com o mesmo orderId. Como impedir outra reserva para a mesma operação?

**Sua resposta:** “precisa guardar esse orderId de alguma forma [...] onde preciso refazer as mesmas chamadas”.

**Avaliação:** correta. Isso introduz idempotência na operação de reserva.

**Resposta ajustada:** persistir uma identidade estável da operação e vinculá-la ao resultado. Na repetição com os mesmos parâmetros, reconhecer a reserva já criada sem alterar novamente o estoque. Se a mesma identidade vier com parâmetros diferentes, rejeitar o uso inconsistente da chave.

Consultar antes de inserir é útil, mas duas chamadas podem encontrar simultaneamente que o registro não existe. Por isso, é necessária uma restrição única no banco. Criação da reserva e atualização do saldo devem ocorrer na mesma transação; uma tentativa que perca a disputa não pode deixar alterações parciais.

### 8. OrderId é suficiente como chave de idempotência?

**Evolução do entendimento:** inicialmente, usamos orderId sob a hipótese simplificada de uma única reserva por pedido. Ao permitir expiração e novas tentativas, essa hipótese deixa de atender ao histórico necessário.

**Decisão refinada:**

| Identificador | Significado |
|---|---|
| OrderId | O pedido ao qual a reserva pertence |
| ReservationRequestId | Uma tentativa específica de reservar estoque |
| Reservation.Id | O registro da reserva produzido por essa tentativa |

ReservationRequestId deve ter unicidade no escopo definido para a operação. Ele permanece igual durante os retries da mesma tentativa. OrderId pode aparecer em reservas históricas diferentes.

**Importante:** gerar uma chave nova para cada retry elimina a proteção contra duplicatas. Uma chave nova só representa uma nova tentativa deliberada.

**Em aberto:** se uma tentativa reservará todos os itens do pedido ou um item por vez. Isso determinará o escopo exato da regra de no máximo uma reserva ativa e os detalhes do contrato.

### 9. Ao repetir uma chamada cuja reserva expirou, devemos criar outra automaticamente?

**Sua resposta:** “a decisão correta é criar uma nova e continuar tentando executar o fluxo, ao inves de retornar a expirada”.

**Avaliação:** continuar a compra pode ser uma política válida, mas a repetição da operação antiga precisa ser distinguida de uma nova tentativa de negócio.

**Resposta ajustada:** uma cópia atrasada de uma requisição não deve adquirir estoque novamente por conta própria. Caso contrário, mensagens antigas poderiam prolongar reservas repetidamente, mesmo após o abandono da compra.

| Situação | Comportamento discutido |
|---|---|
| Repetição de R1 | Reconhecer a reserva original; não reservar novamente |
| Nova tentativa explícita R2 | Verificar se o fluxo permite continuar e disputar estoque novamente |

No contrato didático discutido, o consumidor recebe a identidade da reserva original e a informação de que ela expirou. O formato exato da resposta e a separação entre resposta armazenada do comando e consulta ao estado atual ainda precisam ser definidos. A garantia essencial é que repetir R1 não cria outro efeito de reserva.

Orders pode coordenar a decisão de iniciar R2. Antes de continuar, é necessário considerar o estado do pedido e um eventual pagamento anterior de resultado desconhecido.

### 10. Podemos reativar a reserva expirada para evitar reservar várias vezes?

**Sua interpretação:** “o comportamento seria reativar a expirada e seguir em frente, para evitar reservar multiplas vezes”.

**Avaliação:** precisava corrigir a relação entre histórico, disponibilidade e duplicação.

**Contraexemplo:** a reserva de A expira e libera uma unidade; B reserva essa unidade; uma chamada antiga de A chega. Reativar A sem disputar estoque novamente comprometeria a mesma unidade para duas pessoas.

Uma operação explícita de reativação seria possível, mas precisaria adquirir estoque novamente, tratar concorrência e ter uma nova identidade de operação. Ela representaria uma nova tentativa de negócio.

**Decisão consolidada após o esclarecimento:** preservar a reserva expirada e criar outra para uma nova tentativa explícita. Ter várias reservas históricas é diferente de ter várias reservas ativas. A regra de atividade deve impedir reservas simultâneas indevidas no escopo do pedido.

Essa escolha facilita identificar quando cada tentativa começou, como terminou e a qual tentativa de pagamento estava associada.

## Exemplos técnicos discutidos

### Atualização otimista do saldo

Exemplo didático com versão numérica incrementada pela aplicação. Pressupõe quantidade positiva validada e uma linha de estoque por produto no escopo inicial. A sintaxe dos parâmetros deve ser adaptada ao banco escolhido.

```sql
UPDATE InventoryStock
SET Reserved = Reserved + @quantity,
    Version = Version + 1
WHERE ProductId = @productId
  AND Version = @expectedVersion
  AND OnHand - Reserved >= @quantity;
```

- Uma linha afetada: o saldo foi atualizado dentro da transação.
- Zero linhas: pode haver versão desatualizada, estoque insuficiente ou produto inexistente; o tratamento precisa distinguir as situações relevantes.
- O UPDATE não representa o fluxo completo: o registro da reserva também deve ser persistido na mesma transação. O sucesso só é confirmado depois do commit.

Exemplo da disputa: A e B leem versão 42 e uma unidade disponível. A atualiza a linha para versão 43. B tenta atualizar usando versão 42 e afeta zero linhas. Ao reavaliar o saldo, B encontra disponibilidade zero.

### Bloqueio pessimista no PostgreSQL

Alternativa apresentada para estudo, sem mudar a escolha atual por controle otimista:

```sql
BEGIN;

SELECT *
FROM InventoryStock
WHERE ProductId = @productId
FOR UPDATE;

-- Verificar disponibilidade.
-- Atualizar o saldo e inserir a reserva.

COMMIT;
```

O processamento externo de pagamento deve acontecer fora dessa transação.

### Dados iniciais de uma reserva

Modelo conceitual refinado durante a conversa, ainda sem implementação:

```text
Reservation
  Id
  ReservationRequestId
  OrderId
  ProductId
  Quantity
  Status
  ExpiresAt
```

Persistir os parâmetros da tentativa permite verificar se a mesma chave foi reutilizada para outra solicitação. Para pedidos com múltiplos itens, o modelo precisará explicitar linhas ou agrupamentos de reservas. Unicidade da chave de tentativa e a regra de no máximo uma reserva ativa por escopo são garantias distintas.

## Pontos ainda em aberto

1. Definir o contrato de solicitação de reserva entre Orders e Inventory e os resultados possíveis.
2. Definir quem coordena o checkout e as fronteiras de transação entre módulos.
3. Escolher o banco, a implementação da versão e as restrições de unicidade/atividade.
4. Definir reservas de pedidos com múltiplos itens e a política para falha parcial.
5. Escolher prazo de validade e implementar a disputa entre expiração, liberação e confirmação, evitando liberar ou consumir a mesma reserva duas vezes.
6. Formalizar as transições de pedido, reserva e pagamento, incluindo cancelamento e compensações.
7. Definir idempotência, retries e reconciliação de pagamento, incluindo aprovação tardia após expiração da reserva.
8. Definir a política para iniciar uma nova tentativa de reserva e como ela se relaciona com tentativas anteriores de pagamento.
9. Confirmar o escopo inicial sugerido: um vendedor, produtos físicos e provedor de pagamento simulado.

Próximo assunto sugerido na mentoria: o contrato entre Orders e Inventory. Esses pontos são próximos exercícios, não decisões já tomadas.

## Referências

Fontes técnicas consultadas durante a conversa, para aprofundamento dos mecanismos. As políticas de reserva e de novas tentativas são escolhas do projeto.

- [Microsoft — Arquiteturas comuns de aplicações web em .NET](https://learn.microsoft.com/en-us/dotnet/architecture/modern-web-apps-azure/common-web-application-architectures)
- [Microsoft — Tratamento de conflitos de concorrência no EF Core](https://learn.microsoft.com/en-us/ef/core/saving/concurrency)
- [PostgreSQL — Bloqueios explícitos](https://www.postgresql.org/docs/current/explicit-locking.html)
- [Stripe — Requisições idempotentes](https://docs.stripe.com/api/idempotent_requests)
