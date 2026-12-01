import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from core.models import Company, Outlet


class UUIDModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    class Meta:
        abstract = True


class OutletModel(UUIDModel):
    outlet = models.ForeignKey(Outlet, on_delete=models.PROTECT, related_name='%(class)ss')
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        abstract = True


class Customer(UUIDModel):
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name='customers')
    name = models.CharField(max_length=160)
    phone = models.CharField(max_length=32, blank=True)
    email = models.EmailField(blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['company', 'phone'], condition=~Q(phone=''), name='customer_company_phone_unique')]
    def __str__(self): return self.name


class DiningTable(OutletModel):
    class Status(models.TextChoices): AVAILABLE='available','Available'; OCCUPIED='occupied','Occupied'; INACTIVE='inactive','Inactive'
    name = models.CharField(max_length=80)
    seats = models.PositiveSmallIntegerField(default=2)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.AVAILABLE)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['outlet','name'], name='table_outlet_name_unique')]
    def __str__(self): return f'{self.outlet.name} · {self.name}'


class Reservation(OutletModel):
    class Status(models.TextChoices): BOOKED='booked','Booked'; SEATED='seated','Seated'; CANCELLED='cancelled','Cancelled'; COMPLETED='completed','Completed'
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='reservations')
    table = models.ForeignKey(DiningTable, null=True, blank=True, on_delete=models.PROTECT, related_name='reservations')
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    party_size = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.BOOKED)
    notes = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=Q(ends_at__gt=models.F('starts_at')), name='reservation_positive_period')]


class MenuCategory(OutletModel):
    name = models.CharField(max_length=100)
    sort_order = models.PositiveSmallIntegerField(default=0)
    class Meta:
        ordering = ['sort_order','name']
        constraints = [models.UniqueConstraint(fields=['outlet','name'], name='menu_category_outlet_name_unique')]
    def __str__(self): return self.name


class MenuItem(OutletModel):
    category = models.ForeignKey(MenuCategory, on_delete=models.PROTECT, related_name='items')
    name = models.CharField(max_length=140)
    description = models.CharField(max_length=500, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    is_available = models.BooleanField(default=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['outlet','name'], name='menu_item_outlet_name_unique')]
    def __str__(self): return self.name


class RestaurantOrder(OutletModel):
    class Status(models.TextChoices): OPEN='open','Open'; SENT='sent','Sent to kitchen'; SERVED='served','Served'; CLOSED='closed','Closed'; VOID='void','Void'
    class Channel(models.TextChoices): DINE_IN='dine_in','Dine in'; TAKEAWAY='takeaway','Takeaway'; ONLINE='online','Online'
    table = models.ForeignKey(DiningTable, null=True, blank=True, on_delete=models.PROTECT, related_name='orders')
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.PROTECT, related_name='orders')
    channel = models.CharField(max_length=12, choices=Channel.choices, default=Channel.DINE_IN)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    notes = models.CharField(max_length=500, blank=True)
    public_checkout_key = models.CharField(max_length=64, unique=True, null=True, blank=True, editable=False)


class OrderLine(UUIDModel):
    order = models.ForeignKey(RestaurantOrder, on_delete=models.PROTECT, related_name='lines')
    menu_item = models.ForeignKey(MenuItem, on_delete=models.PROTECT, related_name='order_lines')
    item_name = models.CharField(max_length=140)
    quantity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, validators=[MinValueValidator(0)])
    notes = models.CharField(max_length=300, blank=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0), name='order_line_quantity_positive')]


class RecipeIngredient(UUIDModel):
    menu_item = models.ForeignKey(MenuItem, on_delete=models.PROTECT, related_name='recipe_ingredients')
    inventory_item = models.ForeignKey('InventoryItem', on_delete=models.PROTECT, related_name='recipes')
    quantity = models.DecimalField(max_digits=12, decimal_places=3, validators=[MinValueValidator(Decimal('0.001'))])
    class Meta:
        constraints = [models.UniqueConstraint(fields=['menu_item','inventory_item'], name='recipe_item_ingredient_unique')]


class Invoice(UUIDModel):
    outlet = models.ForeignKey(Outlet, on_delete=models.PROTECT, related_name='invoices')
    order = models.OneToOneField(RestaurantOrder, on_delete=models.PROTECT, related_name='invoice')
    number = models.CharField(max_length=48)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    tax_total = models.DecimalField(max_digits=12, decimal_places=2)
    cgst_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    sgst_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    igst_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    issued_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['outlet','number'], name='invoice_outlet_number_unique')]
    def save(self, *args, **kwargs):
        if self.pk and Invoice.objects.filter(pk=self.pk).exists(): raise ValueError('Issued invoices are immutable.')
        super().save(*args, **kwargs)
    def delete(self,*args,**kwargs): raise ValueError('Issued invoices are immutable.')


class InvoicePayment(UUIDModel):
    class Method(models.TextChoices): CASH='cash','Cash'; CARD='card','Card'; UPI='upi','UPI'; BANK='bank','Bank transfer'; OTHER='other','Other'
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name='payments')
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    method = models.CharField(max_length=8, choices=Method.choices)
    reference = models.CharField(max_length=100, blank=True)
    idempotency_key = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    def save(self, *args, **kwargs):
        if self.pk and InvoicePayment.objects.filter(pk=self.pk).exists(): raise ValueError('Payments are immutable; append a refund or correcting entry.')
        super().save(*args, **kwargs)
    def delete(self,*args,**kwargs): raise ValueError('Payments are immutable; append a refund or correcting entry.')


class KitchenTicket(UUIDModel):
    class Status(models.TextChoices): QUEUED='queued','Queued'; PREPARING='preparing','Preparing'; READY='ready','Ready'; SERVED='served','Served'
    order = models.OneToOneField(RestaurantOrder, on_delete=models.PROTECT, related_name='kitchen_ticket')
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.QUEUED)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class KitchenTicketLine(UUIDModel):
    ticket = models.ForeignKey(KitchenTicket, on_delete=models.PROTECT, related_name='lines')
    order_line = models.ForeignKey(OrderLine, on_delete=models.PROTECT)
    quantity = models.PositiveSmallIntegerField()
    item_name = models.CharField(max_length=140)
    notes = models.CharField(max_length=300, blank=True)


class InventoryItem(OutletModel):
    name = models.CharField(max_length=140)
    unit = models.CharField(max_length=24, help_text='For example kg, L, or each')
    reorder_level = models.DecimalField(max_digits=12, decimal_places=3, default=0, validators=[MinValueValidator(0)])
    is_active = models.BooleanField(default=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['outlet','name'], name='inventory_outlet_name_unique')]
    @property
    def on_hand(self):
        from django.db.models import Sum
        return self.movements.aggregate(total=Sum('quantity_delta'))['total'] or 0
    def __str__(self): return self.name


class StockMovement(UUIDModel):
    class Kind(models.TextChoices): RECEIPT='receipt','Receipt'; CONSUMPTION='consumption','Consumption'; ADJUSTMENT='adjustment','Adjustment'; WASTE='waste','Waste'
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name='movements')
    kind = models.CharField(max_length=12, choices=Kind.choices)
    quantity_delta = models.DecimalField(max_digits=12, decimal_places=3)
    reference = models.CharField(max_length=100, blank=True)
    idempotency_key = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    def save(self, *args, **kwargs):
        if self.pk and StockMovement.objects.filter(pk=self.pk).exists(): raise ValueError('Stock movements are immutable; append a correcting movement.')
        super().save(*args, **kwargs)
    def delete(self,*args,**kwargs): raise ValueError('Stock movements are immutable; append a correcting movement.')


class PurchaseOrder(OutletModel):
    class Status(models.TextChoices): DRAFT='draft','Draft'; ORDERED='ordered','Ordered'; RECEIVED='received','Received'; CANCELLED='cancelled','Cancelled'
    supplier_name = models.CharField(max_length=160)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    ordered_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)


class PurchaseLine(UUIDModel):
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name='lines')
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=12, decimal_places=3, validators=[MinValueValidator(Decimal('0.001'))])
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])


class Room(OutletModel):
    class Status(models.TextChoices): AVAILABLE='available','Available'; OCCUPIED='occupied','Occupied'; CLEANING='cleaning','Cleaning'; OUT_OF_SERVICE='out_of_service','Out of service'
    number = models.CharField(max_length=24)
    room_type = models.CharField(max_length=80)
    nightly_rate = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.AVAILABLE)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['outlet','number'], name='room_outlet_number_unique')]


class RoomBooking(OutletModel):
    class Status(models.TextChoices): BOOKED='booked','Booked'; CHECKED_IN='checked_in','Checked in'; CHECKED_OUT='checked_out','Checked out'; CANCELLED='cancelled','Cancelled'
    room = models.ForeignKey(Room, on_delete=models.PROTECT, related_name='bookings')
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='room_bookings')
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.BOOKED)
    class Meta:
        constraints = [models.CheckConstraint(condition=Q(ends_at__gt=models.F('starts_at')), name='room_booking_positive_period')]


class HousekeepingTask(OutletModel):
    class Status(models.TextChoices): SCHEDULED='scheduled','Scheduled'; IN_PROGRESS='in_progress','In progress'; COMPLETED='completed','Completed'; INSPECTED='inspected','Inspected'
    room = models.ForeignKey(Room,on_delete=models.PROTECT,related_name='housekeeping_tasks')
    assigned_to = models.ForeignKey('StaffProfile',null=True,blank=True,on_delete=models.PROTECT,related_name='housekeeping_tasks')
    due_at = models.DateTimeField()
    status = models.CharField(max_length=16,choices=Status.choices,default=Status.SCHEDULED)
    notes = models.CharField(max_length=500,blank=True)


class BanquetEvent(OutletModel):
    class Status(models.TextChoices): LEAD='lead','Lead'; CONFIRMED='confirmed','Confirmed'; COMPLETED='completed','Completed'; CANCELLED='cancelled','Cancelled'
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='events')
    name = models.CharField(max_length=160)
    starts_at = models.DateTimeField()
    guest_count = models.PositiveIntegerField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.LEAD)
    notes = models.TextField(blank=True)


class StaffProfile(OutletModel):
    user = models.ForeignKey('accounts.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='staff_profiles')
    name = models.CharField(max_length=160)
    job_title = models.CharField(max_length=100)
    phone = models.CharField(max_length=32, blank=True)
    is_active = models.BooleanField(default=True)


class StaffShift(OutletModel):
    staff = models.ForeignKey(StaffProfile, on_delete=models.PROTECT, related_name='shifts')
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    notes = models.CharField(max_length=300, blank=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=Q(ends_at__gt=models.F('starts_at')), name='staff_shift_positive_period')]


class PayrollRun(OutletModel):
    class Status(models.TextChoices): DRAFT='draft','Draft'; APPROVED='approved','Approved'; PAID='paid','Paid'
    period_start=models.DateField()
    period_end=models.DateField()
    status=models.CharField(max_length=12,choices=Status.choices,default=Status.DRAFT)
    created_by=models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='payroll_runs_created')
    approved_by=models.ForeignKey('accounts.User',null=True,blank=True,on_delete=models.PROTECT,related_name='payroll_runs_approved')
    approved_at=models.DateTimeField(null=True,blank=True)
    paid_at=models.DateTimeField(null=True,blank=True)
    payment_reference=models.CharField(max_length=120,blank=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=Q(period_end__gte=models.F('period_start')),name='payroll_run_positive_period'),models.UniqueConstraint(fields=['outlet','period_start','period_end'],name='payroll_run_period_unique')]
        ordering=['-period_start']
    @property
    def gross_total(self):
        from django.db.models import Sum
        return self.entries.aggregate(total=Sum('gross_amount'))['total'] or 0
    @property
    def deductions_total(self):
        from django.db.models import Sum
        return self.entries.aggregate(total=Sum('deductions'))['total'] or 0
    @property
    def net_total(self): return self.gross_total-self.deductions_total
    def save(self,*args,**kwargs):
        if self.pk and PayrollRun.objects.filter(pk=self.pk,status__in=[self.Status.APPROVED,self.Status.PAID]).exists(): raise ValueError('Approved payroll runs are immutable.')
        super().save(*args,**kwargs)
    def delete(self,*args,**kwargs):
        if self.status!=self.Status.DRAFT: raise ValueError('Approved payroll runs are immutable.')
        super().delete(*args,**kwargs)


class PayrollEntry(UUIDModel):
    run=models.ForeignKey(PayrollRun,on_delete=models.PROTECT,related_name='entries')
    staff=models.ForeignKey(StaffProfile,on_delete=models.PROTECT,related_name='payroll_entries')
    gross_amount=models.DecimalField(max_digits=12,decimal_places=2,validators=[MinValueValidator(Decimal('0.00'))])
    deductions=models.DecimalField(max_digits=12,decimal_places=2,default=0,validators=[MinValueValidator(Decimal('0.00'))])
    notes=models.CharField(max_length=300,blank=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['run','staff'],name='payroll_run_staff_unique'),models.CheckConstraint(condition=Q(deductions__lte=models.F('gross_amount')),name='payroll_deductions_not_over_gross')]
    @property
    def net_amount(self): return self.gross_amount-self.deductions
    def save(self,*args,**kwargs):
        run=self.run if self.run_id else None
        if run and run.status!=PayrollRun.Status.DRAFT: raise ValueError('Payroll entries are editable only while the run is a draft.')
        super().save(*args,**kwargs)
    def delete(self,*args,**kwargs):
        if self.run.status!=PayrollRun.Status.DRAFT: raise ValueError('Payroll entries are editable only while the run is a draft.')
        super().delete(*args,**kwargs)
