from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated, BasePermission, SAFE_METHODS
from rest_framework.response import Response

from core.models import AuditLog, Membership, Outlet
from .models import (
    BanquetEvent, Customer, DiningTable, HousekeepingTask, InventoryItem, Invoice, InvoicePayment, KitchenTicket,
    KitchenTicketLine, MenuCategory, MenuItem, PurchaseOrder, RecipeIngredient, Reservation,
    PayrollEntry, PayrollRun, RestaurantOrder, Room, RoomBooking, StaffProfile, StaffShift, StockMovement,
)
from .serializers import (
    BanquetEventSerializer, CustomerSerializer, DiningTableSerializer, InventoryItemSerializer,
    InvoiceSerializer, KitchenTicketSerializer, MenuCategorySerializer, MenuItemSerializer,
    DashboardSummarySerializer, HousekeepingTaskSerializer, PayrollEntrySerializer, PayrollRunSerializer, PurchaseOrderSerializer, RecipeIngredientSerializer, ReservationSerializer, RestaurantOrderSerializer, RoomBookingSerializer,
    RoomSerializer, StaffProfileSerializer, StaffShiftSerializer, StockMovementSerializer,
)


class CompanyScopedViewSet(viewsets.ModelViewSet):
    lookup_value_regex=r'[0-9a-fA-F-]{36}'
    permission_classes=[IsAuthenticated]
    def perform_create(self, serializer):
        obj=serializer.save(); self.audit('created',obj)
    def perform_update(self, serializer):
        obj=serializer.save(); self.audit('updated',obj)
    def perform_destroy(self, instance):
        self.audit('deleted',instance); instance.delete()
    def audit(self, verb, obj):
        outlet=getattr(obj,'outlet',None); company=outlet.company if outlet else getattr(obj,'company',None)
        if company:
            AuditLog.objects.create(company=company,actor=self.request.user,action=f'{obj._meta.model_name}.{verb}',target_type=obj.__class__.__name__,target_id=str(obj.pk))


class OutletScopedViewSet(CompanyScopedViewSet):
    def get_queryset(self):
        # Use a membership subquery instead of a join plus DISTINCT. Several
        # actions lock these rows with SELECT FOR UPDATE, which PostgreSQL
        # rejects when DISTINCT is present.
        visible_company_ids=Membership.objects.filter(user_id=self.request.user.pk).values('company_id')
        return self.queryset.filter(outlet__company_id__in=visible_company_ids)


class ManagerWritePermission(BasePermission):
    """Keep configuration and staff planning changes with company managers."""
    def _manager_for_outlet(self,request,outlet_id):
        if not outlet_id: return False
        return Membership.objects.filter(company__outlets__id=outlet_id,user=request.user,role__in=[Membership.Role.OWNER,Membership.Role.ADMIN]).exists()
    def has_permission(self,request,view):
        if request.method in SAFE_METHODS: return request.user.is_authenticated
        if not request.user.is_authenticated: return False
        outlet_id=request.data.get('outlet')
        if not outlet_id and getattr(view,'action',None)=='create':
            menu_id=request.data.get('menu_item')
            if menu_id: outlet_id=MenuItem.objects.filter(pk=menu_id).values_list('outlet_id',flat=True).first()
        if not outlet_id:
            obj=view.get_queryset().filter(pk=view.kwargs.get(view.lookup_field,'')).first()
            if obj is not None:
                if hasattr(obj,'outlet_id'): outlet_id=obj.outlet_id
                elif hasattr(obj,'menu_item_id'): outlet_id=obj.menu_item.outlet_id
        return self._manager_for_outlet(request,outlet_id)
    def has_object_permission(self,request,view,obj):
        if request.method in SAFE_METHODS: return True
        if hasattr(obj,'outlet_id'): outlet_id=obj.outlet_id
        elif hasattr(obj,'menu_item_id'): outlet_id=obj.menu_item.outlet_id
        else: return False
        return self._manager_for_outlet(request,outlet_id)


class PayrollAdminPermission(BasePermission):
    def has_permission(self,request,view):
        if not request.user.is_authenticated: return False
        if request.method in SAFE_METHODS: return True
        ident=request.data.get('outlet') if isinstance(view,PayrollRunViewSet) and request.method=='POST' else None
        if isinstance(view,PayrollEntryViewSet):
            run_id=request.data.get('run')
            if run_id: ident=PayrollRun.objects.filter(pk=run_id).values_list('outlet_id',flat=True).first()
        if request.method=='POST' and getattr(view,'action',None) not in ('create',None):
            obj=view.get_queryset().filter(pk=view.kwargs.get(view.lookup_field,'')).first()
            if obj is None: return False
            ident=obj.outlet_id if isinstance(obj,PayrollRun) else obj.run.outlet_id
        if request.method in ('PUT','PATCH','DELETE'):
            obj=view.get_queryset().filter(pk=view.kwargs.get(view.lookup_field,'')).first()
            if obj is None: return False
            ident=obj.outlet_id if isinstance(view,PayrollRunViewSet) else obj.run.outlet_id
        if ident is None: return False
        membership=Membership.objects.filter(company__outlets__id=ident,user=request.user).first()
        return membership is not None and membership.role in (Membership.Role.OWNER,Membership.Role.ADMIN)
    def has_object_permission(self,request,view,obj):
        outlet=obj.outlet if isinstance(obj,PayrollRun) else obj.run.outlet
        return Membership.objects.filter(company=outlet.company,user=request.user,role__in=[Membership.Role.OWNER,Membership.Role.ADMIN]).exists()


class CustomerViewSet(CompanyScopedViewSet):
    queryset=Customer.objects.all(); serializer_class=CustomerSerializer
    def get_queryset(self): return self.queryset.filter(company__memberships__user=self.request.user).distinct()


class DiningTableViewSet(OutletScopedViewSet): queryset=DiningTable.objects.all(); serializer_class=DiningTableSerializer
class ReservationViewSet(OutletScopedViewSet):
    queryset=Reservation.objects.select_related('customer','table','outlet'); serializer_class=ReservationSerializer
    @transaction.atomic
    def perform_create(self,serializer):
        values=serializer.validated_data; table=values.get('table')
        if table:
            table=DiningTable.objects.select_for_update(of=('self',)).get(pk=table.pk)
            if values['party_size']>table.seats: raise ValidationError({'party_size':'Party size exceeds the selected table capacity.'})
            start=values['starts_at']; end=values['ends_at']
            if table.reservations.filter(status__in=[Reservation.Status.BOOKED,Reservation.Status.SEATED],starts_at__lt=end,ends_at__gt=start).exists():
                raise ValidationError({'table':'Table already has a reservation for this time.'})
        reservation=serializer.save()
        self.audit('created',reservation)
    @transaction.atomic
    def perform_update(self,serializer):
        reservation=serializer.instance; values=serializer.validated_data
        table=values.get('table',reservation.table)
        if table:
            table=DiningTable.objects.select_for_update(of=('self',)).get(pk=table.pk)
            start=values.get('starts_at',reservation.starts_at); end=values.get('ends_at',reservation.ends_at)
            if table.reservations.filter(status__in=[Reservation.Status.BOOKED,Reservation.Status.SEATED],starts_at__lt=end,ends_at__gt=start).exclude(pk=reservation.pk).exists():
                raise ValidationError({'table':'Table already has a reservation for this time.'})
        reservation=serializer.save()
        self.audit('updated',reservation)
    @action(detail=True,methods=['post'],url_path='transition')
    @transaction.atomic
    def transition(self,request,pk=None):
        reservation=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        next_status=request.data.get('status')
        allowed={Reservation.Status.BOOKED:(Reservation.Status.SEATED,Reservation.Status.CANCELLED),Reservation.Status.SEATED:(Reservation.Status.COMPLETED,)}
        if next_status not in allowed.get(reservation.status,()): raise ValidationError('Reservation must move booked → seated → completed, or booked → cancelled.')
        if next_status==Reservation.Status.SEATED and not reservation.table_id: raise ValidationError({'table':'Assign a table before seating this reservation.'})
        if reservation.table_id:
            table=DiningTable.objects.select_for_update(of=('self',)).get(pk=reservation.table_id)
            if next_status==Reservation.Status.SEATED:
                if table.status!=DiningTable.Status.AVAILABLE: raise ValidationError({'table':'The assigned table is not available.'})
                table.status=DiningTable.Status.OCCUPIED
                table.save(update_fields=['status'])
            elif next_status==Reservation.Status.COMPLETED:
                active_orders=RestaurantOrder.objects.filter(table=table,status__in=[RestaurantOrder.Status.OPEN,RestaurantOrder.Status.SENT,RestaurantOrder.Status.SERVED]).exists()
                other_seated=Reservation.objects.filter(table=table,status=Reservation.Status.SEATED).exclude(pk=reservation.pk).exists()
                if not active_orders and not other_seated:
                    table.status=DiningTable.Status.AVAILABLE
                    table.save(update_fields=['status'])
        reservation.status=next_status; reservation.save(update_fields=['status'])
        self.audit(f'status_{next_status}',reservation)
        return Response(self.get_serializer(reservation).data)
class MenuCategoryViewSet(OutletScopedViewSet): queryset=MenuCategory.objects.all(); serializer_class=MenuCategorySerializer; permission_classes=[IsAuthenticated,ManagerWritePermission]
class MenuItemViewSet(OutletScopedViewSet): queryset=MenuItem.objects.select_related('category'); serializer_class=MenuItemSerializer; permission_classes=[IsAuthenticated,ManagerWritePermission]
class InventoryItemViewSet(OutletScopedViewSet): queryset=InventoryItem.objects.all(); serializer_class=InventoryItemSerializer; permission_classes=[IsAuthenticated,ManagerWritePermission]
class RecipeIngredientViewSet(viewsets.ModelViewSet):
    lookup_value_regex=r'[0-9a-fA-F-]{36}'
    serializer_class=RecipeIngredientSerializer; permission_classes=[IsAuthenticated,ManagerWritePermission]
    def get_queryset(self): return RecipeIngredient.objects.filter(menu_item__outlet__company__memberships__user=self.request.user).select_related('menu_item','inventory_item').distinct()
    def perform_create(self,serializer):
        obj=serializer.save(); self.audit('created',obj)
    def perform_update(self,serializer):
        obj=serializer.save(); self.audit('updated',obj)
    def perform_destroy(self,instance):
        self.audit('deleted',instance); instance.delete()
    def audit(self,verb,obj):
        AuditLog.objects.create(company=obj.menu_item.outlet.company,actor=self.request.user,action=f'recipe_ingredient.{verb}',target_type='RecipeIngredient',target_id=str(obj.pk))
class RoomViewSet(OutletScopedViewSet):
    queryset=Room.objects.all(); serializer_class=RoomSerializer; permission_classes=[IsAuthenticated,ManagerWritePermission]
    @action(detail=True,methods=['post'],url_path='maintenance')
    @transaction.atomic
    def maintenance(self,request,pk=None):
        room=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        if room.status in (Room.Status.OCCUPIED,Room.Status.OUT_OF_SERVICE): raise ValidationError('Only available or cleaning rooms can be placed out of service.')
        room.status=Room.Status.OUT_OF_SERVICE; room.save(update_fields=['status']); self.audit('placed_out_of_service',room)
        return Response(self.get_serializer(room).data)
    @action(detail=True,methods=['post'],url_path='release-maintenance')
    @transaction.atomic
    def release_maintenance(self,request,pk=None):
        room=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        if room.status!=Room.Status.OUT_OF_SERVICE: raise ValidationError('Room is not out of service.')
        unfinished=room.housekeeping_tasks.filter(status__in=[HousekeepingTask.Status.SCHEDULED,HousekeepingTask.Status.IN_PROGRESS,HousekeepingTask.Status.COMPLETED]).exists()
        occupied=room.bookings.filter(status=RoomBooking.Status.CHECKED_IN).exists()
        if unfinished or occupied: raise ValidationError('Resolve active bookings and housekeeping before releasing this room.')
        room.status=Room.Status.AVAILABLE; room.save(update_fields=['status']); self.audit('released_from_maintenance',room)
        return Response(self.get_serializer(room).data)


class HousekeepingTaskViewSet(OutletScopedViewSet):
    queryset=HousekeepingTask.objects.select_related('room','assigned_to'); serializer_class=HousekeepingTaskSerializer
    http_method_names=['get','post','patch','head','options']
    @action(detail=True,methods=['post'],url_path='transition')
    @transaction.atomic
    def transition(self,request,pk=None):
        task=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        next_status=request.data.get('status')
        allowed={HousekeepingTask.Status.SCHEDULED:HousekeepingTask.Status.IN_PROGRESS,HousekeepingTask.Status.IN_PROGRESS:HousekeepingTask.Status.COMPLETED,HousekeepingTask.Status.COMPLETED:HousekeepingTask.Status.INSPECTED}
        if allowed.get(task.status)!=next_status: raise ValidationError('Housekeeping must move scheduled → in progress → completed → inspected.')
        room=Room.objects.select_for_update(of=('self',)).get(pk=task.room_id)
        if next_status==HousekeepingTask.Status.INSPECTED:
            other_open=room.housekeeping_tasks.filter(status__in=[HousekeepingTask.Status.SCHEDULED,HousekeepingTask.Status.IN_PROGRESS,HousekeepingTask.Status.COMPLETED]).exclude(pk=task.pk).exists()
            occupied=room.bookings.filter(status=RoomBooking.Status.CHECKED_IN).exists()
            if not other_open and not occupied and room.status==Room.Status.CLEANING:
                room.status=Room.Status.AVAILABLE; room.save(update_fields=['status'])
        task.status=next_status; task.save(update_fields=['status'])
        self.audit(f'status_{next_status}',task)
        return Response(self.get_serializer(task).data)
class RoomBookingViewSet(OutletScopedViewSet):
    queryset=RoomBooking.objects.select_related('room','customer'); serializer_class=RoomBookingSerializer
    http_method_names=['get','post','head','options']
    @transaction.atomic
    def perform_create(self,serializer):
        values=serializer.validated_data; room=Room.objects.select_for_update(of=('self',)).get(pk=values['room'].pk)
        if room.status==Room.Status.OUT_OF_SERVICE: raise ValidationError({'room':'This room is out of service.'})
        if room.bookings.filter(status__in=[RoomBooking.Status.BOOKED,RoomBooking.Status.CHECKED_IN],starts_at__lt=values['ends_at'],ends_at__gt=values['starts_at']).exists():
            raise ValidationError({'room':'Room already has a booking for this period.'})
        booking=serializer.save(); self.audit('created',booking)
    @action(detail=True,methods=['post'],url_path='transition')
    @transaction.atomic
    def transition(self,request,pk=None):
        booking=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        next_status=request.data.get('status')
        allowed={RoomBooking.Status.BOOKED:(RoomBooking.Status.CHECKED_IN,RoomBooking.Status.CANCELLED),RoomBooking.Status.CHECKED_IN:(RoomBooking.Status.CHECKED_OUT,)}
        if next_status not in allowed.get(booking.status,()): raise ValidationError('Booking must move booked → checked in → checked out, or booked → cancelled.')
        room=Room.objects.select_for_update(of=('self',)).get(pk=booking.room_id)
        booking.status=next_status; booking.save(update_fields=['status'])
        if next_status==RoomBooking.Status.CHECKED_IN:
            if room.status!=Room.Status.AVAILABLE: raise ValidationError({'room':'Room is not ready for check-in.'})
            room.status=Room.Status.OCCUPIED
        elif next_status==RoomBooking.Status.CHECKED_OUT: room.status=Room.Status.CLEANING
        if next_status!=RoomBooking.Status.CANCELLED: room.save(update_fields=['status'])
        self.audit(f'status_{next_status}',booking)
        return Response(self.get_serializer(booking).data)
class BanquetEventViewSet(OutletScopedViewSet):
    queryset=BanquetEvent.objects.select_related('customer'); serializer_class=BanquetEventSerializer
    @action(detail=True,methods=['post'],url_path='transition')
    @transaction.atomic
    def transition(self,request,pk=None):
        event=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        next_status=request.data.get('status')
        allowed={BanquetEvent.Status.LEAD:(BanquetEvent.Status.CONFIRMED,BanquetEvent.Status.CANCELLED),BanquetEvent.Status.CONFIRMED:(BanquetEvent.Status.COMPLETED,BanquetEvent.Status.CANCELLED)}
        if next_status not in allowed.get(event.status,()): raise ValidationError('Event must move lead → confirmed → completed, or be cancelled before completion.')
        event.status=next_status; event.save(update_fields=['status']); self.audit(f'status_{next_status}',event)
        return Response(self.get_serializer(event).data)
class StaffProfileViewSet(OutletScopedViewSet): queryset=StaffProfile.objects.all(); serializer_class=StaffProfileSerializer; permission_classes=[IsAuthenticated,ManagerWritePermission]
class StaffShiftViewSet(OutletScopedViewSet):
    queryset=StaffShift.objects.select_related('staff'); serializer_class=StaffShiftSerializer; permission_classes=[IsAuthenticated,ManagerWritePermission]
    @transaction.atomic
    def perform_create(self,serializer):
        values=serializer.validated_data; staff=StaffProfile.objects.select_for_update(of=('self',)).get(pk=values['staff'].pk)
        if staff.shifts.filter(starts_at__lt=values['ends_at'],ends_at__gt=values['starts_at']).exists(): raise ValidationError({'staff':'Staff member already has a shift during this period.'})
        shift=serializer.save(); self.audit('created',shift)
    @transaction.atomic
    def perform_update(self,serializer):
        values=serializer.validated_data; shift=serializer.instance; staff=values.get('staff',shift.staff)
        StaffProfile.objects.select_for_update(of=('self',)).get(pk=staff.pk)
        start=values.get('starts_at',shift.starts_at); end=values.get('ends_at',shift.ends_at)
        if staff.shifts.filter(starts_at__lt=end,ends_at__gt=start).exclude(pk=shift.pk).exists(): raise ValidationError({'staff':'Staff member already has a shift during this period.'})
        shift=serializer.save(); self.audit('updated',shift)


class PayrollRunViewSet(OutletScopedViewSet):
    queryset=PayrollRun.objects.prefetch_related('entries__staff'); serializer_class=PayrollRunSerializer; permission_classes=[IsAuthenticated,PayrollAdminPermission]
    def get_queryset(self):
        admin_company_ids=Membership.objects.filter(user_id=self.request.user.pk,role__in=[Membership.Role.OWNER,Membership.Role.ADMIN]).values('company_id')
        return self.queryset.filter(outlet__company_id__in=admin_company_ids)
    def perform_create(self,serializer):
        run=serializer.save(created_by=self.request.user); self.audit('created',run)
    @action(detail=True,methods=['post'])
    @transaction.atomic
    def approve(self,request,pk=None):
        run=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        if run.status!=PayrollRun.Status.DRAFT: raise ValidationError('Only draft payroll runs can be approved.')
        if not run.entries.exists(): raise ValidationError('Add staff payroll entries before approval.')
        run.status=PayrollRun.Status.APPROVED; run.approved_by=request.user; run.approved_at=timezone.now()
        PayrollRun.objects.filter(pk=run.pk).update(status=run.status,approved_by=run.approved_by,approved_at=run.approved_at)
        self.audit('approved',run)
        return Response(self.get_serializer(run).data)
    @action(detail=True,methods=['post'],url_path='mark-paid')
    @transaction.atomic
    def mark_paid(self,request,pk=None):
        run=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        if run.status!=PayrollRun.Status.APPROVED: raise ValidationError('Only approved payroll runs can be marked paid.')
        reference=request.data.get('payment_reference','').strip()
        if not reference: raise ValidationError({'payment_reference':'Enter the payroll bank transfer or payout reference.'})
        run.status=PayrollRun.Status.PAID; run.paid_at=timezone.now(); run.payment_reference=reference
        PayrollRun.objects.filter(pk=run.pk).update(status=run.status,paid_at=run.paid_at,payment_reference=reference)
        self.audit('marked_paid',run)
        return Response(self.get_serializer(run).data)
    def audit(self,verb,run):
        AuditLog.objects.create(company=run.outlet.company,actor=self.request.user,action=f'payroll_run.{verb}',target_type='PayrollRun',target_id=str(run.pk),metadata={'status':run.status,'gross_total':str(run.gross_total),'deductions_total':str(run.deductions_total),'net_total':str(run.net_total)})


class PayrollEntryViewSet(OutletScopedViewSet):
    queryset=PayrollEntry.objects.select_related('run','staff','run__outlet'); serializer_class=PayrollEntrySerializer; permission_classes=[IsAuthenticated,PayrollAdminPermission]
    def get_queryset(self):
        admin_company_ids=Membership.objects.filter(user_id=self.request.user.pk,role__in=[Membership.Role.OWNER,Membership.Role.ADMIN]).values('company_id')
        return self.queryset.filter(run__outlet__company_id__in=admin_company_ids)
    def perform_create(self,serializer):
        entry=serializer.save(); self.audit('created',entry)
    def perform_update(self,serializer):
        entry=serializer.save(); self.audit('updated',entry)
    def perform_destroy(self,instance):
        self.audit('deleted',instance); instance.delete()
    def audit(self,verb,entry):
        AuditLog.objects.create(company=entry.run.outlet.company,actor=self.request.user,action=f'payroll_entry.{verb}',target_type='PayrollEntry',target_id=str(entry.pk),metadata={'run_id':str(entry.run_id),'staff_id':str(entry.staff_id),'net_amount':str(entry.net_amount)})


class RestaurantOrderViewSet(OutletScopedViewSet):
    queryset=RestaurantOrder.objects.select_related('table','customer').prefetch_related('lines')
    serializer_class=RestaurantOrderSerializer
    http_method_names=['get','post','head','options']
    @transaction.atomic
    def perform_create(self,serializer):
        order=serializer.save()
        if order.table_id:
            table=order.table.__class__.objects.select_for_update(of=('self',)).get(pk=order.table_id)
            if table.status != table.Status.AVAILABLE: raise ValidationError('This table is not available.')
            table.status=table.Status.OCCUPIED; table.save(update_fields=['status'])
        self.audit('created',order)
    @action(detail=True,methods=['post'],url_path='send-to-kitchen')
    @transaction.atomic
    def send_to_kitchen(self,request,pk=None):
        order=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        if order.status != RestaurantOrder.Status.OPEN: raise ValidationError('Only open orders can be sent to kitchen.')
        lines=list(order.lines.all())
        if not lines: raise ValidationError('An order needs at least one line.')
        ticket=KitchenTicket.objects.create(order=order)
        for line in lines: KitchenTicketLine.objects.create(ticket=ticket,order_line=line,item_name=line.item_name,quantity=line.quantity)
        order.status=RestaurantOrder.Status.SENT; order.save(update_fields=['status'])
        self.audit('sent_to_kitchen',order)
        from rest_framework.renderers import JSONRenderer
        import json
        payload=json.loads(JSONRenderer().render(KitchenTicketSerializer(ticket).data))
        from .realtime import publish_kitchen_ticket
        transaction.on_commit(lambda:publish_kitchen_ticket(order.outlet_id,payload))
        return Response(payload,status=status.HTTP_201_CREATED)
    @action(detail=True,methods=['post'])
    @transaction.atomic
    def close(self,request,pk=None):
        order=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        if order.status in (RestaurantOrder.Status.CLOSED,RestaurantOrder.Status.VOID): raise ValidationError('Order is already closed or void.')
        lines=list(order.lines.all())
        if not lines: raise ValidationError('An order needs at least one line.')
        subtotal=Decimal('0.00'); tax=Decimal('0.00')
        for line in lines:
            amount=(line.unit_price*line.quantity).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
            subtotal+=amount; tax+=(amount*line.tax_rate/Decimal('100')).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        number=f"{timezone.localdate():%Y%m%d}-{order.pk.hex.upper()}"
        required={}
        for line in lines:
            for recipe in line.menu_item.recipe_ingredients.select_related('inventory_item'):
                required[recipe.inventory_item_id]=(recipe.inventory_item,required.get(recipe.inventory_item_id,(None,Decimal('0')))[1]+recipe.quantity*line.quantity)
        locked_stock={item_id:InventoryItem.objects.select_for_update(of=('self',)).get(pk=item_id) for item_id in required}
        for item_id,(item,quantity) in required.items():
            if locked_stock[item_id].on_hand < quantity: raise ValidationError(f'Insufficient stock for {item.name}; invoice was not issued.')
        company=order.outlet.company
        cgst=sgst=igst=Decimal('0.00')
        if tax and company.gst_state_code and order.outlet.gst_state_code:
            if company.gst_state_code == order.outlet.gst_state_code:
                cgst=(tax/2).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP); sgst=tax-cgst
            else: igst=tax
        invoice=Invoice.objects.create(outlet=order.outlet,order=order,number=number,subtotal=subtotal,tax_total=tax,cgst_total=cgst,sgst_total=sgst,igst_total=igst,total=subtotal+tax)
        from finance.services import invoice_posting
        invoice_posting(invoice)
        for item_id,(item,quantity) in required.items():
            StockMovement.objects.create(item=locked_stock[item_id],kind=StockMovement.Kind.CONSUMPTION,quantity_delta=-quantity,reference=f'Order {order.pk}',idempotency_key=f'order:{order.pk}:recipe:{item_id}')
            AuditLog.objects.create(company=company,actor=request.user,action='stock.consumed_for_order',target_type='InventoryItem',target_id=str(item_id),metadata={'order_id':str(order.pk),'quantity_delta':str(-quantity)})
        order.status=RestaurantOrder.Status.CLOSED; order.save(update_fields=['status'])
        if order.table_id:
            order.table.status=order.table.Status.AVAILABLE; order.table.save(update_fields=['status'])
        self.audit('invoiced',order)
        return Response(InvoiceSerializer(invoice).data,status=status.HTTP_201_CREATED)


class InvoiceViewSet(viewsets.ReadOnlyModelViewSet):
    lookup_value_regex=r'[0-9a-fA-F-]{36}'
    serializer_class=InvoiceSerializer; permission_classes=[IsAuthenticated]
    def get_queryset(self):
        visible_company_ids=Membership.objects.filter(user_id=self.request.user.pk).values('company_id')
        return Invoice.objects.filter(outlet__company_id__in=visible_company_ids)
    @action(detail=True,methods=['post'])
    @transaction.atomic
    def payments(self,request,pk=None):
        invoice=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        from .serializers import InvoicePaymentSerializer
        key=request.data.get('idempotency_key')
        existing=InvoicePayment.objects.select_related('invoice').filter(idempotency_key=key).first() if key else None
        if existing:
            try: same_amount=existing.amount==Decimal(str(request.data.get('amount')))
            except (TypeError,ValueError,InvalidOperation): same_amount=False
            if existing.invoice_id!=invoice.pk or not same_amount or existing.method!=request.data.get('method') or existing.reference!=request.data.get('reference',''):
                raise ValidationError({'idempotency_key':'This key was already used for different payment data.'})
            return Response(InvoiceSerializer(invoice).data,status=status.HTTP_200_OK)
        serializer=InvoicePaymentSerializer(data={**request.data,'invoice':str(invoice.pk)},context={'request':request})
        serializer.is_valid(raise_exception=True)
        paid=invoice.payments.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        if serializer.validated_data['amount']>invoice.total-paid: raise ValidationError('Payment exceeds invoice balance due.')
        try:
            with transaction.atomic():
                payment=serializer.save()
                from finance.services import payment_posting
                payment_posting(payment)
        except IntegrityError:
            existing=InvoicePayment.objects.select_related('invoice').filter(idempotency_key=key).first()
            if not existing: raise
            if existing.invoice_id!=invoice.pk or existing.amount!=serializer.validated_data['amount'] or existing.method!=serializer.validated_data['method'] or existing.reference!=serializer.validated_data.get('reference',''):
                raise ValidationError({'idempotency_key':'This key was already used for different payment data.'})
            return Response(InvoiceSerializer(invoice).data,status=status.HTTP_200_OK)
        AuditLog.objects.create(company=invoice.outlet.company,actor=request.user,action='invoice.payment_recorded',target_type='InvoicePayment',target_id=str(payment.pk),metadata={'invoice':str(invoice.pk),'amount':str(payment.amount),'method':payment.method,'idempotency_key':payment.idempotency_key})
        return Response(InvoiceSerializer(invoice).data,status=status.HTTP_201_CREATED)


class KitchenTicketViewSet(viewsets.ReadOnlyModelViewSet):
    lookup_value_regex=r'[0-9a-fA-F-]{36}'
    serializer_class=KitchenTicketSerializer; permission_classes=[IsAuthenticated]
    def get_queryset(self):
        visible_company_ids=Membership.objects.filter(user_id=self.request.user.pk).values('company_id')
        return KitchenTicket.objects.filter(order__outlet__company_id__in=visible_company_ids).prefetch_related('lines')
    @action(detail=True,methods=['post'],url_path='transition')
    @transaction.atomic
    def transition(self,request,pk=None):
        ticket=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        next_status=request.data.get('status')
        allowed={KitchenTicket.Status.QUEUED:KitchenTicket.Status.PREPARING,KitchenTicket.Status.PREPARING:KitchenTicket.Status.READY,KitchenTicket.Status.READY:KitchenTicket.Status.SERVED}
        if allowed.get(ticket.status)!=next_status: raise ValidationError('Kitchen status must advance queued → preparing → ready → served.')
        ticket.status=next_status; ticket.save(update_fields=['status','updated_at'])
        if next_status==KitchenTicket.Status.SERVED:
            order=ticket.order
            if order.status==RestaurantOrder.Status.SENT:
                order.status=RestaurantOrder.Status.SERVED; order.save(update_fields=['status'])
                AuditLog.objects.create(company=order.outlet.company,actor=request.user,action='restaurant_order.served',target_type='RestaurantOrder',target_id=str(order.pk))
        AuditLog.objects.create(company=ticket.order.outlet.company,actor=request.user,action='kitchen_ticket.transitioned',target_type='KitchenTicket',target_id=str(ticket.pk),metadata={'status':next_status})
        from rest_framework.renderers import JSONRenderer
        import json
        payload=json.loads(JSONRenderer().render(KitchenTicketSerializer(ticket).data))
        from .realtime import publish_kitchen_ticket
        transaction.on_commit(lambda:publish_kitchen_ticket(ticket.order.outlet_id,payload))
        return Response(payload)


class StockMovementViewSet(viewsets.ReadOnlyModelViewSet):
    lookup_value_regex=r'[0-9a-fA-F-]{36}'
    serializer_class=StockMovementSerializer; permission_classes=[IsAuthenticated]
    def get_queryset(self): return StockMovement.objects.filter(item__outlet__company__memberships__user=self.request.user).select_related('item').distinct()
    @transaction.atomic
    def create(self,request,*args,**kwargs):
        serializer=self.get_serializer(data=request.data); serializer.is_valid(raise_exception=True)
        data=serializer.validated_data; key=data['idempotency_key']
        existing=StockMovement.objects.filter(idempotency_key=key).first()
        if existing:
            if (existing.item_id,existing.kind,existing.quantity_delta,existing.reference)!=(data['item'].pk,data['kind'],data['quantity_delta'],data.get('reference','')):
                raise ValidationError({'idempotency_key':'This key was already used for different stock movement data.'})
            return Response(self.get_serializer(existing).data,status=status.HTTP_200_OK)
        item=InventoryItem.objects.select_for_update(of=('self',)).get(pk=data['item'].pk)
        if item.on_hand+data['quantity_delta']<0: raise ValidationError('This movement would make stock negative.')
        try:
            with transaction.atomic():
                movement=serializer.save()
        except IntegrityError:
            existing=StockMovement.objects.filter(idempotency_key=key).first()
            if not existing: raise
            if (existing.item_id,existing.kind,existing.quantity_delta,existing.reference)!=(data['item'].pk,data['kind'],data['quantity_delta'],data.get('reference','')):
                raise ValidationError({'idempotency_key':'This key was already used for different stock movement data.'})
            return Response(self.get_serializer(existing).data,status=status.HTTP_200_OK)
        AuditLog.objects.create(company=movement.item.outlet.company,actor=request.user,action='stock_movement.recorded',target_type='StockMovement',target_id=str(movement.pk),metadata={'kind':movement.kind,'delta':str(movement.quantity_delta),'idempotency_key':movement.idempotency_key})
        return Response(self.get_serializer(movement).data,status=status.HTTP_201_CREATED)


class PurchaseOrderViewSet(OutletScopedViewSet):
    queryset=PurchaseOrder.objects.prefetch_related('lines__item'); serializer_class=PurchaseOrderSerializer
    http_method_names=['get','post','patch','head','options']
    def perform_create(self,serializer): po=serializer.save(); self.audit('created',po)
    def perform_update(self,serializer): po=serializer.save(); self.audit('updated',po)
    @action(detail=True,methods=['post'])
    @transaction.atomic
    def place(self,request,pk=None):
        po=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        if po.status!=PurchaseOrder.Status.DRAFT: raise ValidationError('Only draft purchase orders can be placed.')
        if not po.lines.exists(): raise ValidationError('Add purchase lines before placing the order.')
        po.status=PurchaseOrder.Status.ORDERED; po.ordered_at=timezone.now(); po.save(update_fields=['status','ordered_at'])
        self.audit('placed',po); return Response(self.get_serializer(po).data)
    @action(detail=True,methods=['post'])
    @transaction.atomic
    def receive(self,request,pk=None):
        po=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        if po.status!=PurchaseOrder.Status.ORDERED: raise ValidationError('Only placed purchase orders can be received.')
        for line in po.lines.select_for_update(of=('self',)).all():
            item=InventoryItem.objects.select_for_update(of=('self',)).get(pk=line.item_id)
            StockMovement.objects.create(item=item,kind=StockMovement.Kind.RECEIPT,quantity_delta=line.quantity,reference=f'Purchase order {po.pk}',idempotency_key=f'po:{po.pk}:line:{line.pk}')
        from finance.services import purchase_receipt_posting
        purchase_receipt_posting(po)
        po.status=PurchaseOrder.Status.RECEIVED; po.received_at=timezone.now(); po.save(update_fields=['status','received_at'])
        self.audit('received',po); return Response(self.get_serializer(po).data)
    @action(detail=True,methods=['post'])
    @transaction.atomic
    def cancel(self,request,pk=None):
        po=self.get_queryset().select_for_update(of=('self',)).get(pk=pk)
        if po.status not in (PurchaseOrder.Status.DRAFT,PurchaseOrder.Status.ORDERED): raise ValidationError('Only draft or ordered purchase orders can be cancelled.')
        po.status=PurchaseOrder.Status.CANCELLED; po.save(update_fields=['status'])
        self.audit('cancelled',po); return Response(self.get_serializer(po).data)


class DashboardSummaryViewSet(viewsets.ViewSet):
    serializer_class=DashboardSummarySerializer
    permission_classes=[IsAuthenticated]
    def list(self,request):
        outlets=Membership.objects.filter(user=request.user).values_list('company_id',flat=True)
        outlet_qs=DiningTable.objects.filter(outlet__company_id__in=outlets)
        sales=Invoice.objects.filter(outlet__company_id__in=outlets,issued_at__date=timezone.localdate()).values('outlet_id','outlet__name').annotate(total=Sum('total')).order_by('outlet__name')
        return Response({'tables':{'available':outlet_qs.filter(status='available').count(),'occupied':outlet_qs.filter(status='occupied').count()},'open_orders':RestaurantOrder.objects.filter(outlet__company_id__in=outlets,status__in=['open','sent','served']).count(),'active_reservations':Reservation.objects.filter(outlet__company_id__in=outlets,status='booked').count(),'queued_kitchen_tickets':KitchenTicket.objects.filter(order__outlet__company_id__in=outlets,status__in=['queued','preparing']).count(),'low_stock_items':sum(1 for item in InventoryItem.objects.filter(outlet__company_id__in=outlets,is_active=True) if item.on_hand <= item.reorder_level),'outlet_sales_today':[{'outlet_id':str(row['outlet_id']),'outlet':row['outlet__name'],'total':str(row['total'])} for row in sales]})
