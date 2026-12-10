"""Order lifecycle bridge for centralized logistics. Provider state is never fabricated."""
from django.db import transaction
from .models import DeliveryJob
from .services import append_stage, mark_ready, cancel_job


def after_status_change(order, old, new):
    job = DeliveryJob.objects.filter(order=order).first()
    if not job:
        return
    if new == "preparing" and job.stage == "order_confirmed":
        append_stage(job, "preparing")
    elif new == "ready":
        transaction.on_commit(lambda oid=order.pk: _ready(oid))
    elif new == "cancelled":
        transaction.on_commit(lambda oid=order.pk: _cancel(oid))
    elif new == "completed" and job.manual:
        transaction.on_commit(lambda oid=order.pk: _manual_delivered(oid))


def _ready(order_id):
    from orders.models import Order
    order = Order.objects.filter(pk=order_id).first()
    if order:
        mark_ready(order)


def _cancel(order_id):
    from orders.models import Order
    order = Order.objects.filter(pk=order_id).first()
    if order:
        cancel_job(order, "customer")


def _manual_delivered(order_id):
    job = DeliveryJob.objects.filter(order_id=order_id, manual=True).first()
    if job and job.stage == "manual_delivery":
        append_stage(job, "delivered", "Restaurant marked the manually delivered order complete")
