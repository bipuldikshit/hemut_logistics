"""Shipment schemas."""

from pydantic import BaseModel


class ShipmentResponse(BaseModel):
    id: str
    tracking_id: str
    origin: str
    destination: str
    status: str
    eta: str | None
    carrier: str | None
    weight_kg: str | None
    items: list | dict | None
    notes: str | None
    created_at: str | None
    updated_at: str | None
