using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;

namespace Inventory.Contracts
{
    public class ReserveStockResult
    {
        public Guid? ReservationId { get; private set; }
        public string? Message { get; private set; }
        public DateTimeOffset? ExpiresAt { get; private set; }
        public ReserveStockOutcome Status { get; private set; }

        private ReserveStockResult() { }

        public static ReserveStockResult Reserved(Guid reservationId, DateTimeOffset expiresAt) => new ReserveStockResult
        {
            ReservationId = reservationId,
            ExpiresAt = expiresAt,
            Status = ReserveStockOutcome.Reserved
        };

        public static ReserveStockResult InsufficientStock(string message) => new ReserveStockResult()
        {
            Message = message,
            Status = ReserveStockOutcome.InsufficientStock
        };

        public static ReserveStockResult RequestConflict(Guid reservationId) => new ReserveStockResult
        {
            ReservationId = reservationId,            
            Status = ReserveStockOutcome.RequestConflict
        };

        public static ReserveStockResult AlreadyReserved(Guid reservationId) => new ReserveStockResult
        {
            ReservationId = reservationId,
            Message = "Already reserved",
            Status = ReserveStockOutcome.AlreadyReserved
        };
    }

    public enum ReserveStockOutcome
    {
        Reserved,
        InsufficientStock,
        RequestConflict,
        AlreadyReserved
    }
}