"""
Telemetry module for MachPay SDK.

Handles:
- Metric collection and aggregation
- Batch emission to MachPay Receiver
- Prometheus metrics exposition

Example:
    >>> from machpay.telemetry import TelemetryEmitter
    >>> emitter = TelemetryEmitter(agent_id, receiver_url, http)
    >>> await emitter.start()
    >>> emitter.record_interaction(vendor_id, success=True, latency_ms=45)
"""

from __future__ import annotations

# Will be implemented in Phase 3
# from machpay.telemetry.emitter import TelemetryEmitter
# from machpay.telemetry.models import TelemetryPacket, InteractionMetrics
# from machpay.telemetry.buffer import RingBuffer

__all__ = [
    # "TelemetryEmitter",
    # "TelemetryPacket",
    # "InteractionMetrics",
    # "RingBuffer",
]


