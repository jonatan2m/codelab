O inventory garante quem consegue reservar o ultimo item, mas a forma que isso é feito não está claro.
Provavel que seja um item numa tabela e a reserva recebe um identificador


Status possiveis
Pedido 				   | Pending, AwaitingPayment, Confirmed, Cancelled |
Tentativa de pagamento | Pending, Processing, Succeeded, Failed, Unknown |

Um timeout indica que não sabemos o resultado, e não que aconteceu um erro.

Garantir que os valores não sofram race-condition com lock otimista.
	- nem todo update na entidade demanda atualizar a versão
	- comparação acontece no WHERE do UPDATE
	- retornar zero linhas afetadas indica que algo não foi encontrado naquela query
	- não precisa expor ao client HTTP, pode permancer dentro do inventory (achei confuso isso)

Outra forma de tratar race-condition
	> Operação atômica (verifica e altera tudo de uma vez)
	UPDATE Produtos
	SET Estoque = Estoque - 1
	WHERE Id = 10 AND Estoque > 0;

	> Serialização por fila — Kafka
	publicar mensagens usando ProdutoId como chave da partição.
	ajuda a controlar a concorrência mas precisa isolar as forma de escrita e a idempotência.

	> Lock distribuído
	Colocar o lock dentro do Redis, com TTL.
	Recomendações: identificador único por aquisição, lock atomicamente verificando esse identificador e considerar renovação TTL ou fencing tokens. (aqui precisa de mais atenção)

	> Recomendação de quando usar cada um:
	- Controle de estoque -> operações atômicas
	- Edição de produto -> lock otimista com versão
	- Criação de produto -> controle de idempotência e constraints
	- Processamento assincrono -> Kafka particionado por entidade
	- Recursos compartilhados por instância -> lock distribuido




Criar a reserva e atualizar saldo do estoque precisa acontecer na mesma transação (operação atômica)

Ter o OrderId como chave de idempotência para reserva não é uma boa. se puder expirar uma reserva e criar novas tentativas, essa chave ficaria duplicada e o processo não aconteceria.


Identificador 		   | Significado |

 OrderId    		   | O pedido ao qual a reserva pertence |
 ReservationRequestId  | Uma tentativa específica de reservar estoque |
 Reservation.Id        | O registro da reserva produzido por essa tentativa

 ReservationRequestId permanece igual durante os retries

 Ao repetir uma chamada para uma reserva que já expirou, não criar uma nova automaticamente.
 É preciso passar pelo fluxo completo de reserva no estoque

 Não posso reativar uma reserva expirada, precisa criar uma nova pra ter a disputa do estoque.

 Dados iniciais de uma reserva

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

Catalog - serviço que vai guardar os itens
ProductId
Name
Description
Currency
UnitPrice

Inventory - Serviço que cuida do estoque
Id - acho que não precisa ter um Id próprio.
ProductId
OnHand (quantidade fisica)
Reserved (quantidade reservada)
Version - pra saber quando teve mudança 

Reservas - 
Id - identifica a reserva
OrderId (ou consegue reservar todos os itens ou não consegue nenhum)
ReservationRequestId (representa o pedido único que o cliente fez)
ExpiredAt - quando expira essa reserva
Status - resultado da reserva (se foi cancelada, expirada, ou finalizada)
Items [{OrderItemId ProductId, Quantity}]

Cliente pede pra reservar (OrderId). Pega cada produto, vê se pode alterar o Inventory pra cada item e retorna o resultado. 
se conseguir fazer com todos os itens, deixa a reserva aberta, aguardando o usuário finalizar o pagamento.


Vai ter 3 resultados possiveis

Conseguiu reservar (Id da reserva)
Não conseguiu reservar (informa o que aconteceu, não possui estoque disponivel e etc)
Conflito (já existe uma reserva para determinado OrderId)

HMAC e operações seguras
Quando temos operações críticas, como transferência de dinheiro, utilizamos o HMAC, que é uma forma de saber se uma requisição pode ter sido alterada no meio do caminho.
Esse token é enviado no Header HTTP e o servidor verifica se o conteúdo recebido bate com o body do request, pois ele faz o mesmo processo de serialização.