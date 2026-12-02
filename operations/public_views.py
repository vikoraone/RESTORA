import uuid
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_http_methods

from core.models import AuditLog
from core.models import Outlet
from .models import Customer, MenuCategory, MenuItem, OrderLine, RestaurantOrder


@require_http_methods(["GET", "POST"])
def public_order(request, outlet_id):
    outlet = get_object_or_404(Outlet, pk=outlet_id, is_active=True)
    categories = MenuCategory.objects.filter(outlet=outlet).order_by("sort_order", "name")
    menu_items = MenuItem.objects.filter(outlet=outlet, is_available=True).select_related("category").order_by("category__sort_order", "name")
    error = ""
    form_name = ""
    phone = ""
    key = request.POST.get("checkout_key", "") if request.method == "POST" else ""
    if request.method == "POST":
        form_name = request.POST.get("name", "").strip()[:160]
        phone = request.POST.get("phone", "").strip()[:32]
        if len(key) != 32 or any(char not in "0123456789abcdef" for char in key.lower()):
            error = "Please refresh the page and try again."
        elif len(form_name) < 2 or not phone:
            error = "Enter your name and phone number."
        else:
            quantities = []
            try:
                for item in menu_items:
                    raw_quantity = request.POST.get(f"qty_{item.pk}", "0")
                    quantity = int(raw_quantity or 0)
                    if quantity < 0 or quantity > 50:
                        raise ValueError
                    if quantity:
                        quantities.append((item, quantity))
            except (TypeError, ValueError):
                error = "Each quantity must be a number from 0 to 50."
            if not error and (not quantities or len(quantities) > 30):
                error = "Choose at least one item (up to 30 different items)."
            if not error:
                try:
                    with transaction.atomic():
                        previous = RestaurantOrder.objects.filter(public_checkout_key=key).first()
                        if previous and previous.outlet_id != outlet.pk:
                            error = "This order form has expired. Please refresh and try again."
                        elif previous:
                            order = previous
                        else:
                            # Lock each selected live menu row while snapshotting price and tax.
                            locked_ids = [item.pk for item, _ in quantities]
                            locked = {item.pk: item for item in MenuItem.objects.select_for_update().filter(
                                pk__in=locked_ids, outlet=outlet, is_available=True
                            )}
                            if len(locked) != len(locked_ids):
                                error = "A selected item is no longer available. Please refresh the menu."
                            else:
                                customer, _ = Customer.objects.get_or_create(
                                    company=outlet.company,
                                    phone=phone,
                                    defaults={"name": form_name},
                                )
                                order = RestaurantOrder.objects.create(
                                    outlet=outlet,
                                    customer=customer,
                                    channel=RestaurantOrder.Channel.ONLINE,
                                    notes="Public online order — pay at venue",
                                    public_checkout_key=key,
                                )
                                for item, quantity in quantities:
                                    live_item = locked[item.pk]
                                    OrderLine.objects.create(
                                        order=order,
                                        menu_item=live_item,
                                        item_name=live_item.name,
                                        quantity=quantity,
                                        unit_price=live_item.price,
                                        tax_rate=live_item.tax_rate,
                                    )
                                AuditLog.objects.create(
                                    company=outlet.company,
                                    actor=None,
                                    action="order.public_checkout_created",
                                    target_type="RestaurantOrder",
                                    target_id=str(order.pk),
                                    metadata={"outlet_id": str(outlet.pk), "channel": "online"},
                                )
                except IntegrityError:
                    # If two submissions race on the same key, the unique constraint
                    # rolls back the loser and it reuses the already-created order.
                    previous = RestaurantOrder.objects.filter(public_checkout_key=key).first()
                    if not previous or previous.outlet_id != outlet.pk:
                        raise
                    order = previous
                if not error:
                    total = sum((line.unit_price * line.quantity * (Decimal("1") + line.tax_rate / Decimal("100")) for line in order.lines.all()), Decimal("0.00"))
                    return render(request, "public_order_success.html", {"outlet": outlet, "order": order, "total": total})

    return render(request, "public_order.html", {
        "outlet": outlet,
        "categories": categories,
        "menu_items": menu_items,
        "error": error,
        "form_name": form_name,
        "phone": phone,
                    "checkout_key": key or uuid.uuid4().hex,
    })
