from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from core.models import Company, Membership, Outlet
from .models import (
    Customer, DiningTable, HousekeepingTask, InventoryItem, Invoice, InvoicePayment, KitchenTicket, PayrollEntry,
    MenuCategory, MenuItem, PurchaseLine, PurchaseOrder, RecipeIngredient,
    Reservation, RestaurantOrder, Room, RoomBooking, StaffProfile, StockMovement,
)


class HospitalityOperationsTests(TestCase):
    def setUp(self):
        self.user=User.objects.create_user(username='manager',email='manager@example.com',password='Strong-test-password-123')
        self.company=Company.objects.create(name='Harbor House')
        from finance.services import ensure_chart
        ensure_chart(self.company)
        Membership.objects.create(company=self.company,user=self.user,role=Membership.Role.OWNER)
        self.outlet=Outlet.objects.create(company=self.company,name='Central',code='CEN')
        self.customer=Customer.objects.create(company=self.company,name='Asha',phone='9000000001')
        self.table=DiningTable.objects.create(outlet=self.outlet,name='T1',seats=4)
        self.category=MenuCategory.objects.create(outlet=self.outlet,name='Main')
        self.dish=MenuItem.objects.create(outlet=self.outlet,category=self.category,name='Paneer bowl',price=Decimal('10.00'),tax_rate=Decimal('5.00'))
        self.stock=InventoryItem.objects.create(outlet=self.outlet,name='Paneer',unit='kg',reorder_level=Decimal('0.500'))
        StockMovement.objects.create(item=self.stock,kind=StockMovement.Kind.RECEIPT,quantity_delta=Decimal('2.000'),idempotency_key='opening-stock')
        self.recipe=RecipeIngredient.objects.create(menu_item=self.dish,inventory_item=self.stock,quantity=Decimal('0.250'))
        self.client=APIClient(); self.client.force_authenticate(self.user)

    def create_order(self, quantity=2):
        return self.client.post('/api/operations/orders/',{'outlet':str(self.outlet.id),'table':str(self.table.id),'channel':'dine_in','lines':[{'menu_item':str(self.dish.id),'quantity':quantity}]},format='json')

    def test_pos_kot_invoice_payment_and_stock_are_integrated(self):
        self.company.gst_state_code='27'; self.company.save(update_fields=['gst_state_code'])
        self.outlet.gst_state_code='27'; self.outlet.save(update_fields=['gst_state_code'])
        response=self.create_order(); self.assertEqual(response.status_code,201,response.data)
        order_id=response.data['id']; self.assertEqual(self.table.__class__.objects.get(pk=self.table.pk).status,DiningTable.Status.OCCUPIED)
        kitchen=self.client.post(f'/api/operations/orders/{order_id}/send-to-kitchen/',{},format='json'); self.assertEqual(kitchen.status_code,201,kitchen.data)
        ticket_id=kitchen.data['id']; self.assertEqual(len(kitchen.data['lines']),1)
        transition=self.client.post(f'/api/operations/kitchen-tickets/{ticket_id}/transition/',{'status':'preparing'},format='json'); self.assertEqual(transition.status_code,200,transition.data)
        close=self.client.post(f'/api/operations/orders/{order_id}/close/',{},format='json'); self.assertEqual(close.status_code,201,close.data)
        self.assertEqual(close.data['total'],'21.00')
        self.assertEqual(close.data['cgst_total'],'0.50'); self.assertEqual(close.data['sgst_total'],'0.50')
        self.assertEqual(self.stock.__class__.objects.get(pk=self.stock.pk).on_hand,Decimal('1.500'))
        self.assertEqual(self.table.__class__.objects.get(pk=self.table.pk).status,DiningTable.Status.AVAILABLE)
        paid=self.client.post(f"/api/operations/invoices/{close.data['id']}/payments/",{'amount':'21.00','method':'upi','idempotency_key':'payment-1'},format='json')
        self.assertEqual(paid.status_code,201,paid.data); self.assertEqual(paid.data['balance_due'],'0.00')
        from finance.models import JournalEntry
        entries=JournalEntry.objects.filter(company=self.company)
        self.assertEqual(entries.count(),2)
        self.assertTrue(all(entry.total_debit==entry.total_credit for entry in entries))
        balance=self.client.get(f'/api/finance/trial-balance/?company={self.company.pk}')
        self.assertEqual(balance.status_code,200); self.assertEqual(balance.data['total_debit'],balance.data['total_credit'])
        duplicate=self.client.post(f"/api/operations/invoices/{close.data['id']}/payments/",{'amount':'1.00','method':'cash','idempotency_key':'payment-1'},format='json')
        self.assertEqual(duplicate.status_code,400)
        with self.assertRaises(ValueError):
            Invoice.objects.get(pk=close.data['id']).save()
        with self.assertRaises(ValueError):
            InvoicePayment.objects.get(idempotency_key='payment-1').save()

    def test_public_checkout_creates_online_order_and_is_idempotent(self):
        key='a' * 32
        url=f'/order/{self.outlet.pk}/'
        page=self.client.get(url)
        self.assertEqual(page.status_code,200)
        payload={'checkout_key':key,'name':'Public Guest','phone':'9000000099',f'qty_{self.dish.pk}':'2'}
        response=self.client.post(url,payload)
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'Order received')
        order=RestaurantOrder.objects.get(public_checkout_key=key)
        self.assertEqual(order.channel,RestaurantOrder.Channel.ONLINE)
        self.assertEqual(order.lines.get().quantity,2)
        self.assertEqual(order.lines.get().unit_price,Decimal('10.00'))
        self.assertTrue(self.company.audit_logs.filter(action='order.public_checkout_created',target_id=str(order.pk)).exists())
        duplicate=self.client.post(url,payload)
        self.assertEqual(duplicate.status_code,200)
        self.assertEqual(RestaurantOrder.objects.filter(public_checkout_key=key).count(),1)
        self.assertEqual(order.lines.count(),1)

    def test_public_checkout_rejects_zero_quantity(self):
        response=self.client.post(f'/order/{self.outlet.pk}/',{
            'checkout_key':'b' * 32,'name':'Guest','phone':'9000000098',
            f'qty_{self.dish.pk}':'0',
        })
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'Choose at least one item')
        self.assertFalse(RestaurantOrder.objects.filter(public_checkout_key='b' * 32).exists())

    def test_manual_accounting_journal_requires_balanced_lines(self):
        accounts={account.code:account for account in self.company.accounts.all()}
        url='/api/finance/journals/'
        payload={'company':str(self.company.pk),'description':'Opening cash','idempotency_key':'opening-1','lines':[{'account':str(accounts['1000'].pk),'debit':'100.00'},{'account':str(accounts['4000'].pk),'credit':'100.00'}]}
        invalid=self.client.post(url,{**payload,'lines':[payload['lines'][0]]},format='json'); self.assertEqual(invalid.status_code,400)
        valid=self.client.post(url,payload,format='json'); self.assertEqual(valid.status_code,201,valid.data)
        self.assertEqual(valid.data['lines'][0]['debit'],'100.00')

    def test_sale_fails_atomically_when_recipe_stock_is_insufficient(self):
        response=self.create_order(quantity=100); self.assertEqual(response.status_code,201,response.data)
        close=self.client.post(f"/api/operations/orders/{response.data['id']}/close/",{},format='json')
        self.assertEqual(close.status_code,400); self.assertFalse(Invoice.objects.exists())
        self.assertEqual(self.stock.__class__.objects.get(pk=self.stock.pk).on_hand,Decimal('2.000'))

    def test_purchase_receipt_posts_stock_once(self):
        po=self.client.post('/api/operations/purchase-orders/',{'outlet':str(self.outlet.id),'supplier_name':'Fresh Foods','lines':[{'item':str(self.stock.id),'quantity':'3.000','unit_cost':'12.00'}]},format='json')
        self.assertEqual(po.status_code,201,po.data)
        placed=self.client.post(f"/api/operations/purchase-orders/{po.data['id']}/place/",{},format='json'); self.assertEqual(placed.status_code,200,placed.data)
        received=self.client.post(f"/api/operations/purchase-orders/{po.data['id']}/receive/",{},format='json'); self.assertEqual(received.status_code,200,received.data)
        self.assertEqual(self.stock.__class__.objects.get(pk=self.stock.pk).on_hand,Decimal('5.000'))
        again=self.client.post(f"/api/operations/purchase-orders/{po.data['id']}/receive/",{},format='json'); self.assertEqual(again.status_code,400)
        self.assertEqual(StockMovement.objects.filter(reference=f"Purchase order {po.data['id']}").count(),1)
        from finance.models import JournalEntry
        entry=JournalEntry.objects.get(source_type='purchase_receipt',source_id=po.data['id'])
        self.assertEqual(entry.total_debit,entry.total_credit)

    def test_reservation_rejects_conflicting_table_time(self):
        payload={'outlet':str(self.outlet.id),'customer':str(self.customer.id),'table':str(self.table.id),'starts_at':'2026-12-01T10:00:00Z','ends_at':'2026-12-01T11:00:00Z','party_size':3}
        first=self.client.post('/api/operations/reservations/',payload,format='json'); self.assertEqual(first.status_code,201,first.data)
        conflict=self.client.post('/api/operations/reservations/',{**payload,'starts_at':'2026-12-01T10:30:00Z','ends_at':'2026-12-01T11:30:00Z'},format='json')
        self.assertEqual(conflict.status_code,400)

    def test_room_booking_rejects_overlap_and_cross_outlet_relations(self):
        room=Room.objects.create(outlet=self.outlet,number='101',room_type='Queen',nightly_rate='90.00')
        payload={'outlet':str(self.outlet.id),'room':str(room.id),'customer':str(self.customer.id),'starts_at':'2026-12-02T12:00:00Z','ends_at':'2026-12-04T12:00:00Z'}
        first=self.client.post('/api/operations/room-bookings/',payload,format='json'); self.assertEqual(first.status_code,201,first.data)
        overlap=self.client.post('/api/operations/room-bookings/',{**payload,'starts_at':'2026-12-03T12:00:00Z'},format='json'); self.assertEqual(overlap.status_code,400)
        checked_in=self.client.post(f"/api/operations/room-bookings/{first.data['id']}/transition/",{'status':'checked_in'},format='json')
        self.assertEqual(checked_in.status_code,200,checked_in.data)
        self.assertEqual(Room.objects.get(pk=room.pk).status,Room.Status.OCCUPIED)
        checked_out=self.client.post(f"/api/operations/room-bookings/{first.data['id']}/transition/",{'status':'checked_out'},format='json')
        self.assertEqual(checked_out.status_code,200,checked_out.data)
        self.assertEqual(Room.objects.get(pk=room.pk).status,Room.Status.CLEANING)
        available=self.client.patch(f'/api/operations/rooms/{room.pk}/',{'status':'available'},format='json')
        self.assertEqual(available.status_code,200,available.data)
        self.assertEqual(available.data['status'],Room.Status.AVAILABLE)

    def test_housekeeping_task_can_be_assigned_to_outlet_staff(self):
        room=Room.objects.create(outlet=self.outlet,number='102',room_type='Twin',nightly_rate='75.00')
        staff=StaffProfile.objects.create(outlet=self.outlet,name='Mira',job_title='Housekeeper')
        task=self.client.post('/api/operations/housekeeping/',{'outlet':str(self.outlet.id),'room':str(room.id),'assigned_to':str(staff.id),'due_at':'2026-12-04T09:00:00Z','notes':'Prepare for arrival'},format='json')
        self.assertEqual(task.status_code,201,task.data); self.assertEqual(task.data['status'],HousekeepingTask.Status.SCHEDULED)

    def test_catalog_and_customer_records_can_be_created_through_api(self):
        category=self.client.post('/api/operations/menu-categories/',{'outlet':str(self.outlet.pk),'name':'Drinks','sort_order':1},format='json')
        self.assertEqual(category.status_code,201,category.data)
        item=self.client.post('/api/operations/menu-items/',{'outlet':str(self.outlet.pk),'category':category.data['id'],'name':'Lime Soda','price':'45.00','tax_rate':'5.00'},format='json')
        self.assertEqual(item.status_code,201,item.data)
        stock=self.client.post('/api/operations/inventory-items/',{'outlet':str(self.outlet.pk),'name':'Lime','unit':'kg','reorder_level':'1.000'},format='json')
        self.assertEqual(stock.status_code,201,stock.data); self.assertEqual(stock.data['on_hand'],'0.000')
        table=self.client.post('/api/operations/tables/',{'outlet':str(self.outlet.pk),'name':'T2','seats':2},format='json')
        self.assertEqual(table.status_code,201,table.data)
        customer=self.client.post('/api/operations/customers/',{'company':str(self.company.pk),'name':'API Guest','phone':'9000000022'},format='json')
        self.assertEqual(customer.status_code,201,customer.data)

    def test_banquet_event_can_be_created_and_confirmed(self):
        event=self.client.post('/api/operations/banquet-events/',{'outlet':str(self.outlet.pk),'customer':str(self.customer.pk),'name':'Company dinner','starts_at':'2026-12-10T18:00:00Z','guest_count':40,'notes':'Demo event'},format='json')
        self.assertEqual(event.status_code,201,event.data); self.assertEqual(event.data['status'],'lead')
        confirmed=self.client.patch(f"/api/operations/banquet-events/{event.data['id']}/",{'status':'confirmed'},format='json')
        self.assertEqual(confirmed.status_code,200,confirmed.data); self.assertEqual(confirmed.data['status'],'confirmed')

    def test_staff_shift_rejects_an_overlapping_shift(self):
        staff=StaffProfile.objects.create(outlet=self.outlet,name='Ravi',job_title='Server')
        payload={'outlet':str(self.outlet.pk),'staff':str(staff.pk),'starts_at':'2026-12-05T09:00:00Z','ends_at':'2026-12-05T17:00:00Z'}
        first=self.client.post('/api/operations/shifts/',payload,format='json')
        self.assertEqual(first.status_code,201,first.data)
        overlap=self.client.post('/api/operations/shifts/',{**payload,'starts_at':'2026-12-05T16:00:00Z','ends_at':'2026-12-05T20:00:00Z'},format='json')
        self.assertEqual(overlap.status_code,400)

    def test_payroll_draft_approval_and_finalization(self):
        staff=StaffProfile.objects.create(outlet=self.outlet,name='Nila',job_title='Server')
        run=self.client.post('/api/operations/payroll-runs/',{'outlet':str(self.outlet.id),'period_start':'2026-11-01','period_end':'2026-11-30'},format='json')
        self.assertEqual(run.status_code,201,run.data)
        entry=self.client.post('/api/operations/payroll-entries/',{'run':run.data['id'],'staff':str(staff.id),'gross_amount':'30000.00','deductions':'1500.00','notes':'November'},format='json')
        self.assertEqual(entry.status_code,201,entry.data); self.assertEqual(entry.data['net_amount'],'28500.00')
        approved=self.client.post(f"/api/operations/payroll-runs/{run.data['id']}/approve/",{},format='json')
        self.assertEqual(approved.status_code,200,approved.data); self.assertEqual(approved.data['net_total'],'28500.00')
        blocked=self.client.post('/api/operations/payroll-entries/',{'run':run.data['id'],'staff':str(staff.id),'gross_amount':'1.00','deductions':'0.00'},format='json')
        self.assertEqual(blocked.status_code,400)
        missing_ref=self.client.post(f"/api/operations/payroll-runs/{run.data['id']}/mark-paid/",{},format='json'); self.assertEqual(missing_ref.status_code,400)
        paid=self.client.post(f"/api/operations/payroll-runs/{run.data['id']}/mark-paid/",{'payment_reference':'BANK-REF-001'},format='json')
        self.assertEqual(paid.status_code,200,paid.data); self.assertEqual(paid.data['status'],'paid')
        with self.assertRaises(ValueError): PayrollEntry.objects.get(pk=entry.data['id']).save()

    def test_nonmember_cannot_read_outlet_records(self):
        stranger=User.objects.create_user(username='stranger',email='stranger@example.com',password='Strong-test-password-456')
        client=APIClient(); client.force_authenticate(stranger)
        response=client.get('/api/operations/tables/')
        self.assertEqual(response.status_code,200); self.assertEqual(response.data,[])

