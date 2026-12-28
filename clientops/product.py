"""Private product feedback for the customer's own administrator."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, HTTPException, Query
from pydantic import Field, field_validator
from sqlalchemy import text

from .hardening import unsafe
from .models import Strict


class Feedback(Strict):
    category: Literal["setup", "investigation", "other"]
    rating: int = Field(strict=True, ge=1, le=5)
    message: str = Field(min_length=1, max_length=1000)

    @field_validator("message")
    @classmethod
    def safe(cls, value):
        if not value.strip() or unsafe(value):
            raise ValueError("Remove sensitive content")
        return value.strip()


def register_product(app, identity, store):
    Tenant = Annotated[str, Depends(identity)]

    @app.post("/product-feedback", status_code=201)
    def send_feedback(data: Feedback, tenant: Tenant):
        with store.connection(tenant) as db:
            return {
                "id": db.scalar(
                    text("""INSERT INTO product_feedback(tenant,category,rating,message)
                VALUES(:t,:category,:rating,:message) RETURNING id"""),
                    dict(t=tenant, **data.model_dump()),
                )
            }

    @app.get("/product-feedback")
    def feedback_inbox(tenant: Tenant, offset: int = Query(0, ge=0)):
        with store.connection(tenant) as db:
            return [
                dict(row)
                for row in db.execute(
                    text("""SELECT id,category,rating,message,created_at,reviewed_at
              FROM product_feedback WHERE tenant=:t ORDER BY created_at DESC,id LIMIT 21 OFFSET :offset"""),
                    dict(t=tenant, offset=offset),
                ).mappings()
            ]

    @app.post("/product-feedback/{feedback_id}/review")
    def acknowledge_feedback(feedback_id: UUID, tenant: Tenant):
        with store.connection(tenant) as db:
            reviewed = db.scalar(
                text("""UPDATE product_feedback SET reviewed_at=coalesce(reviewed_at,now())
               WHERE tenant=:t AND id=:id RETURNING reviewed_at"""),
                dict(t=tenant, id=feedback_id),
            )
            if not reviewed:
                raise HTTPException(404, "Feedback not found")
            return {"reviewed_at": reviewed}
