using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;

namespace Inventory.Contracts
{
    public interface IInventoryReservations
    {
        Task<ReserveStockResult> ReserveAsync(ReserveStockRequest request,
            CancellationToken cancellationToken = default);
    }
}