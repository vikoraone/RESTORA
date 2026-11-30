from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from accounts.models import User
from .models import Company,Membership,Outlet,AuditLog
from operations.models import (BanquetEvent, Customer, DiningTable, HousekeepingTask, InventoryItem, Invoice, InvoicePayment, KitchenTicket, MenuCategory, MenuItem, OrderLine, PayrollEntry, PayrollRun, PurchaseLine, PurchaseOrder, RecipeIngredient, Reservation, RestaurantOrder, Room, RoomBooking, StaffProfile, StaffShift, StockMovement)
from finance.models import Account, JournalEntry, JournalLine
admin.site.register(User,UserAdmin)
@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin): list_display=('name','legal_name','gstin','created_at'); search_fields=('name','gstin')
admin.site.register(Membership); admin.site.register(Outlet); admin.site.register(AuditLog)
for model in (BanquetEvent,Customer,DiningTable,HousekeepingTask,InventoryItem,KitchenTicket,MenuCategory,MenuItem,OrderLine,PayrollEntry,PayrollRun,PurchaseLine,PurchaseOrder,RecipeIngredient,Reservation,RestaurantOrder,Room,RoomBooking,StaffProfile,StaffShift):
 admin.site.register(model)
class ImmutableLedgerAdmin(admin.ModelAdmin):
 def get_readonly_fields(self,request,obj=None): return tuple(field.name for field in self.model._meta.fields)
 def has_add_permission(self,request): return False
 def has_delete_permission(self,request,obj=None): return False
admin.site.register(Invoice,ImmutableLedgerAdmin); admin.site.register(InvoicePayment,ImmutableLedgerAdmin); admin.site.register(StockMovement,ImmutableLedgerAdmin); admin.site.register(Account); admin.site.register(JournalEntry,ImmutableLedgerAdmin); admin.site.register(JournalLine,ImmutableLedgerAdmin)
