using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;

namespace Inventory.Contracts
{
    public class ReserveStockRequest
    {
        public Guid OrderId { get; set; }
        public Guid ReservationRequestId { get; set; }
        
        public required (Guid OrderItemId, int ProductId, int Quantity)[] Items { get; init; }
    }

  
}