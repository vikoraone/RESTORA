from django.db import transaction
from decimal import Decimal
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field

from .models import (
    BanquetEvent, Customer, DiningTable, HousekeepingTask, InventoryItem, Invoice, InvoicePayment, KitchenTicket,
    MenuCategory, MenuItem, OrderLine, PayrollEntry, PayrollRun, PurchaseLine, PurchaseOrder, RecipeIngredient, Reservation,
    RestaurantOrder, Room, RoomBooking, StaffProfile, StaffShift, StockMovement,
)


class OutletModelSerializer(serializers.ModelSerializer):
    def validate_outlet(self, outlet):
        if not outlet.company.memberships.filter(user=self.context['request'].user).exists():
            raise serializers.ValidationError('You are not a member of this outlet company.')
        return outlet


class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = ['id','company','name','phone','email','notes','created_at']
        read_only_fields = ['id','created_at']
    def validate_company(self, company):
        if not company.memberships.filter(user=self.context['request'].user).exists(): raise serializers.ValidationError('Company membership required.')
        return company


class DiningTableSerializer(OutletModelSerializer):
    class Meta:
        model = DiningTable
        fields = ['id','outlet','name','seats','status','created_at']
        read_only_fields = ['id','created_at']


class ReservationSerializer(OutletModelSerializer):
    class Meta:
        model = Reservation
        fields = ['id','outlet','customer','table','starts_at','ends_at','party_size','status','notes','created_at']
        read_only_fields = ['id','created_at','status']
    def validate(self, attrs):
        if 'status' in self.initial_data: raise serializers.ValidationError({'status':'Use the reservation transition endpoint to change status.'})
        outlet = attrs.get('outlet', getattr(self.instance,'outlet',None))
        customer = attrs.get('customer', getattr(self.instance,'customer',None))
        table = attrs.get('table', getattr(self.instance,'table',None))
        if customer and customer.company_id != outlet.company_id: raise serializers.ValidationError({'customer':'Customer must belong to the outlet company.'})
        if table and table.outlet_id != outlet.id: raise serializers.ValidationError({'table':'Table must belong to this outlet.'})
        party_size=attrs.get('party_size',getattr(self.instance,'party_size',None))
        if table and party_size and party_size>table.seats: raise serializers.ValidationError({'party_size':'Party size exceeds the selected table capacity.'})
        starts=attrs.get('starts_at',getattr(self.instance,'starts_at',None)); ends=attrs.get('ends_at',getattr(self.instance,'ends_at',None))
        if table and starts and ends and table.reservations.filter(status__in=['booked','seated'],starts_at__lt=ends,ends_at__gt=starts).exclude(pk=getattr(self.instance,'pk',None)).exists(): raise serializers.ValidationError({'table':'Table already has a reservation for this time.'})
        return attrs


class MenuCategorySerializer(OutletModelSerializer):
    class Meta:
        model = MenuCategory
        fields = ['id','outlet','name','sort_order']
        read_only_fields = ['id']


class MenuItemSerializer(OutletModelSerializer):
    class Meta:
        model = MenuItem
        fields = ['id','outlet','category','name','description','price','tax_rate','is_available']
        read_only_fields = ['id']
    def validate(self, attrs):
        outlet = attrs.get('outlet', getattr(self.instance,'outlet',None)); category = attrs.get('category', getattr(self.instance,'category',None))
        if category and outlet and category.outlet_id != outlet.id: raise serializers.ValidationError({'category':'Category must belong to this outlet.'})
        return attrs


class OrderLineInputSerializer(serializers.Serializer):
    menu_item = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1,max_value=10000)
    notes = serializers.CharField(max_length=300, allow_blank=True, required=False)


class RestaurantOrderSerializer(OutletModelSerializer):
    lines = OrderLineInputSerializer(many=True, write_only=True, required=False)
    items = serializers.SerializerMethodField()
    class Meta:
        model = RestaurantOrder
        fields = ['id','outlet','table','customer','channel','status','notes','created_at','lines','items']
        read_only_fields = ['id','status','created_at','items']
    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_items(self, obj):
        return [{'id':str(line.id),'menu_item':str(line.menu_item_id),'item_name':line.item_name,'quantity':line.quantity,'unit_price':str(line.unit_price),'tax_rate':str(line.tax_rate)} for line in obj.lines.all()]
    def validate(self, attrs):
        outlet=attrs.get('outlet',getattr(self.instance,'outlet',None)); table=attrs.get('table'); customer=attrs.get('customer'); raw=self.initial_data.get('lines',[])
        if table and table.outlet_id != outlet.id: raise serializers.ValidationError({'table':'Table must belong to this outlet.'})
        if customer and customer.company_id != outlet.company_id: raise serializers.ValidationError({'customer':'Customer must belong to this outlet company.'})
        if not self.instance and not raw: raise serializers.ValidationError({'lines':'Add at least one menu item.'})
        for row in raw:
            from .models import MenuItem
            item=MenuItem.objects.filter(pk=row.get('menu_item'),outlet=outlet,is_available=True).first()
            if not item: raise serializers.ValidationError({'lines':f"Menu item {row.get('menu_item')} is unavailable at this outlet."})
        return attrs
    @transaction.atomic
    def create(self, validated_data):
        rows=validated_data.pop('lines'); order=RestaurantOrder.objects.create(**validated_data)
        for row in rows:
            from .models import MenuItem
            item=MenuItem.objects.select_for_update().get(pk=row['menu_item'],outlet=order.outlet,is_available=True)
            OrderLine.objects.create(order=order,menu_item=item,item_name=item.name,quantity=row['quantity'],unit_price=item.price,tax_rate=item.tax_rate,notes=row.get('notes',''))
        return order


class InvoiceSerializer(serializers.ModelSerializer):
    paid_total=serializers.SerializerMethodField()
    balance_due=serializers.SerializerMethodField()
    class Meta:
        model=Invoice
        fields=['id','outlet','order','number','subtotal','tax_total','cgst_total','sgst_total','igst_total','total','issued_at','paid_total','balance_due']
    @extend_schema_field(serializers.DecimalField(max_digits=12,decimal_places=2))
    def get_paid_total(self,obj): return str(sum((p.amount for p in obj.payments.all()),start=0))
    @extend_schema_field(serializers.DecimalField(max_digits=12,decimal_places=2))
    def get_balance_due(self,obj): return str(obj.total-sum((p.amount for p in obj.payments.all()),start=0))


class InvoicePaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model=InvoicePayment
        fields=['id','invoice','amount','method','reference','idempotency_key','created_at']
        read_only_fields=['id','created_at']
        extra_kwargs={'amount':{'min_value':Decimal('0.01')}}


class RecipeIngredientSerializer(serializers.ModelSerializer):
    class Meta:
        model=RecipeIngredient
        fields=['id','menu_item','inventory_item','quantity']
        read_only_fields=['id']
    def validate(self,attrs):
        menu=attrs.get('menu_item',getattr(self.instance,'menu_item',None)); stock=attrs.get('inventory_item',getattr(self.instance,'inventory_item',None))
        if menu and stock and menu.outlet_id != stock.outlet_id: raise serializers.ValidationError('Recipe menu item and ingredient must belong to the same outlet.')
        if menu and not menu.outlet.company.memberships.filter(user=self.context['request'].user).exists(): raise serializers.ValidationError('You cannot access this outlet.')
        return attrs


class KitchenTicketSerializer(serializers.ModelSerializer):
    lines=serializers.SerializerMethodField()
    class Meta:
        model=KitchenTicket
        fields=['id','order','status','created_at','updated_at','lines']
    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_lines(self,obj): return [{'item_name':x.item_name,'quantity':x.quantity,'notes':x.order_line.notes} for x in obj.lines.all()]


class InventoryItemSerializer(OutletModelSerializer):
    on_hand=serializers.DecimalField(max_digits=12,decimal_places=3,read_only=True)
    class Meta:
        model=InventoryItem
        fields=['id','outlet','name','unit','reorder_level','is_active','on_hand']


class StockMovementSerializer(serializers.ModelSerializer):
    idempotency_key=serializers.CharField(max_length=100,validators=[])
    class Meta:
        model=StockMovement
        fields=['id','item','kind','quantity_delta','reference','idempotency_key','created_at']
        read_only_fields=['id','created_at']
    def validate(self,attrs):
        item=attrs['item']; delta=attrs['quantity_delta']; kind=attrs['kind']
        if not item.outlet.company.memberships.filter(user=self.context['request'].user).exists(): raise serializers.ValidationError({'item':'You cannot access this outlet.'})
        if kind in (StockMovement.Kind.RECEIPT,) and delta<=0: raise serializers.ValidationError({'quantity_delta':'Receipts must be positive.'})
        if kind in (StockMovement.Kind.CONSUMPTION,StockMovement.Kind.WASTE) and delta>=0: raise serializers.ValidationError({'quantity_delta':'Consumption and waste must be negative.'})
        if kind == StockMovement.Kind.ADJUSTMENT and delta==0: raise serializers.ValidationError({'quantity_delta':'Adjustment cannot be zero.'})
        return attrs


class PurchaseLineSerializer(serializers.ModelSerializer):
    class Meta:
        model=PurchaseLine
        fields=['id','item','quantity','unit_cost']
        read_only_fields=['id']


class PurchaseOrderSerializer(OutletModelSerializer):
    lines=PurchaseLineSerializer(many=True,required=False)
    class Meta:
        model=PurchaseOrder
        fields=['id','outlet','supplier_name','status','ordered_at','received_at','created_at','lines']
        read_only_fields=['id','status','ordered_at','received_at','created_at']
    def validate(self,attrs):
        outlet=attrs.get('outlet',getattr(self.instance,'outlet',None)); rows=self.initial_data.get('lines',[])
        if not self.instance and not rows: raise serializers.ValidationError({'lines':'At least one line is required.'})
        from .models import InventoryItem
        for row in rows:
            if not InventoryItem.objects.filter(pk=row.get('item'),outlet=outlet).exists(): raise serializers.ValidationError({'lines':'Every stock item must belong to this outlet.'})
        return attrs
    @transaction.atomic
    def create(self,validated_data):
        rows=validated_data.pop('lines'); po=PurchaseOrder.objects.create(**validated_data)
        for row in rows: PurchaseLine.objects.create(purchase_order=po,**row)
        return po
    @transaction.atomic
    def update(self,instance,validated_data):
        if instance.status!=PurchaseOrder.Status.DRAFT: raise serializers.ValidationError('Only draft purchase orders can be edited.')
        rows=validated_data.pop('lines',None)
        for field,value in validated_data.items(): setattr(instance,field,value)
        instance.save()
        if rows is not None:
            instance.lines.all().delete()
            for row in rows: PurchaseLine.objects.create(purchase_order=instance,**row)
        return instance


class RoomSerializer(OutletModelSerializer):
    class Meta:
        model=Room
        fields=['id','outlet','number','room_type','nightly_rate','status']
        read_only_fields=['id','status']
    def validate(self,attrs):
        if 'status' in self.initial_data: raise serializers.ValidationError({'status':'Use room booking, housekeeping, or maintenance actions to change room status.'})
        return attrs


class RoomBookingSerializer(OutletModelSerializer):
    class Meta:
        model=RoomBooking
        fields=['id','outlet','room','customer','starts_at','ends_at','status','created_at']
        read_only_fields=['id','created_at','status']
    def validate(self,attrs):
        outlet=attrs.get('outlet',getattr(self.instance,'outlet',None)); room=attrs.get('room'); customer=attrs.get('customer')
        if room and room.outlet_id != outlet.id: raise serializers.ValidationError({'room':'Room must belong to this outlet.'})
        if customer and customer.company_id != outlet.company_id: raise serializers.ValidationError({'customer':'Customer must belong to this company.'})
        start=attrs.get('starts_at',getattr(self.instance,'starts_at',None)); end=attrs.get('ends_at',getattr(self.instance,'ends_at',None))
        if room and start and end and room.bookings.filter(status__in=['booked','checked_in'],starts_at__lt=end,ends_at__gt=start).exclude(pk=getattr(self.instance,'pk',None)).exists(): raise serializers.ValidationError({'room':'Room already has a booking for this period.'})
        return attrs


class HousekeepingTaskSerializer(OutletModelSerializer):
    class Meta:
        model=HousekeepingTask
        fields=['id','outlet','room','assigned_to','due_at','status','notes','created_at']
        read_only_fields=['id','created_at','status']
    def validate(self,attrs):
        if 'status' in self.initial_data: raise serializers.ValidationError({'status':'Use the housekeeping transition endpoint to change status.'})
        outlet=attrs.get('outlet',getattr(self.instance,'outlet',None)); room=attrs.get('room'); staff=attrs.get('assigned_to')
        if room and room.outlet_id != outlet.id: raise serializers.ValidationError({'room':'Room must belong to this outlet.'})
        if staff and staff.outlet_id != outlet.id: raise serializers.ValidationError({'assigned_to':'Staff profile must belong to this outlet.'})
        return attrs


class BanquetEventSerializer(OutletModelSerializer):
    class Meta:
        model=BanquetEvent
        fields=['id','outlet','customer','name','starts_at','guest_count','status','notes']
        read_only_fields=['status']
    def validate(self,attrs):
        if 'status' in self.initial_data: raise serializers.ValidationError({'status':'Use the event transition endpoint to change status.'})
        outlet=attrs.get('outlet',getattr(self.instance,'outlet',None)); customer=attrs.get('customer')
        if customer and customer.company_id != outlet.company_id: raise serializers.ValidationError({'customer':'Customer must belong to this company.'})
        return attrs


class StaffProfileSerializer(OutletModelSerializer):
    class Meta:
        model=StaffProfile
        fields=['id','outlet','user','name','job_title','phone','is_active']
    def validate(self,attrs):
        outlet=attrs.get('outlet',getattr(self.instance,'outlet',None)); user=attrs.get('user')
        if user and not outlet.company.memberships.filter(user=user).exists(): raise serializers.ValidationError({'user':'Linked staff user must be a member of this company.'})
        return attrs


class StaffShiftSerializer(OutletModelSerializer):
    class Meta:
        model=StaffShift
        fields=['id','outlet','staff','starts_at','ends_at','notes']
    def validate(self,attrs):
        outlet=attrs.get('outlet',getattr(self.instance,'outlet',None)); staff=attrs.get('staff')
        if staff and staff.outlet_id != outlet.id: raise serializers.ValidationError({'staff':'Staff profile must belong to this outlet.'})
        starts=attrs.get('starts_at',getattr(self.instance,'starts_at',None)); ends=attrs.get('ends_at',getattr(self.instance,'ends_at',None))
        if staff and starts and ends and staff.shifts.filter(starts_at__lt=ends,ends_at__gt=starts).exclude(pk=getattr(self.instance,'pk',None)).exists(): raise serializers.ValidationError({'staff':'Staff member already has a shift during this period.'})
        return attrs


class PayrollRunSerializer(OutletModelSerializer):
    gross_total=serializers.DecimalField(max_digits=14,decimal_places=2,read_only=True)
    deductions_total=serializers.DecimalField(max_digits=14,decimal_places=2,read_only=True)
    net_total=serializers.DecimalField(max_digits=14,decimal_places=2,read_only=True)
    class Meta:
        model=PayrollRun
        fields=['id','outlet','period_start','period_end','status','gross_total','deductions_total','net_total','created_by','approved_by','approved_at','paid_at','payment_reference','created_at']
        read_only_fields=['id','status','created_by','approved_by','approved_at','paid_at','payment_reference','created_at','gross_total','deductions_total','net_total']
    def validate(self,attrs):
        outlet=attrs.get('outlet',getattr(self.instance,'outlet',None)); start=attrs.get('period_start',getattr(self.instance,'period_start',None)); end=attrs.get('period_end',getattr(self.instance,'period_end',None))
        if outlet and start and end and start<=end and PayrollRun.objects.filter(outlet=outlet,period_start__lte=end,period_end__gte=start).exclude(pk=getattr(self.instance,'pk',None)).exists(): raise serializers.ValidationError('Payroll periods cannot overlap for an outlet.')
        return attrs


class PayrollEntrySerializer(serializers.ModelSerializer):
    net_amount=serializers.DecimalField(max_digits=12,decimal_places=2,read_only=True)
    class Meta:
        model=PayrollEntry
        fields=['id','run','staff','gross_amount','deductions','net_amount','notes']
        read_only_fields=['id','net_amount']
    def validate(self,attrs):
        run=attrs.get('run',getattr(self.instance,'run',None)); staff=attrs.get('staff',getattr(self.instance,'staff',None))
        if run and staff and staff.outlet_id != run.outlet_id: raise serializers.ValidationError({'staff':'Staff profile must belong to the payroll outlet.'})
        if run and run.status!=PayrollRun.Status.DRAFT: raise serializers.ValidationError({'run':'Payroll entries can only be added to draft runs.'})
        if attrs.get('deductions',getattr(self.instance,'deductions',0)) > attrs.get('gross_amount',getattr(self.instance,'gross_amount',0)): raise serializers.ValidationError({'deductions':'Deductions cannot exceed gross pay.'})
        return attrs


class DashboardSummarySerializer(serializers.Serializer):
    tables=serializers.DictField(child=serializers.IntegerField())
    open_orders=serializers.IntegerField()
    active_reservations=serializers.IntegerField()
    queued_kitchen_tickets=serializers.IntegerField()
    low_stock_items=serializers.IntegerField()
    outlet_sales_today=serializers.ListField(child=serializers.DictField())
