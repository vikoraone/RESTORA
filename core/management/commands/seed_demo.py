from django.core.management.base import BaseCommand

from accounts.models import User
from core.models import Company, Membership, Outlet
from operations.models import Customer, DiningTable, InventoryItem, MenuCategory, MenuItem, RecipeIngredient, Room, StockMovement


class Command(BaseCommand):
    help = 'Create a local demo company and outlet for an existing user.'

    def add_arguments(self, parser):
        parser.add_argument('--email', required=True, help='Existing user email to own the demo workspace.')

    def handle(self, *args, **options):
        user = User.objects.get(email=options['email'])
        company, _ = Company.objects.get_or_create(name=f'RESTORA Demo Hospitality ({user.email})')
        from finance.services import ensure_chart
        ensure_chart(company)
        Membership.objects.get_or_create(company=company, user=user, defaults={'role': Membership.Role.OWNER})
        outlet, _ = Outlet.objects.get_or_create(company=company, code='DEMO-01', defaults={'name': 'Central Kitchen'})
        category, _ = MenuCategory.objects.get_or_create(outlet=outlet, name='House favourites')
        dish, _ = MenuItem.objects.get_or_create(outlet=outlet, name='Garden bowl', defaults={'category':category,'price':'12.00','tax_rate':'5.00','description':'Seasonal vegetables and grains'})
        ingredient, _ = InventoryItem.objects.get_or_create(outlet=outlet, name='Seasonal vegetables', defaults={'unit':'kg','reorder_level':'2.000'})
        StockMovement.objects.get_or_create(idempotency_key=f'restora-demo-opening-stock:{company.pk}', defaults={'item':ingredient,'kind':StockMovement.Kind.RECEIPT,'quantity_delta':'20.000','reference':'Demo opening stock'})
        RecipeIngredient.objects.get_or_create(menu_item=dish, inventory_item=ingredient, defaults={'quantity':'0.300'})
        DiningTable.objects.get_or_create(outlet=outlet, name='Table 1', defaults={'seats':4})
        Room.objects.get_or_create(outlet=outlet, number='101', defaults={'room_type':'Queen','nightly_rate':'95.00'})
        Customer.objects.get_or_create(company=company, phone='9000000000', defaults={'name':'Demo Guest','email':'guest@example.com'})
        self.stdout.write(self.style.SUCCESS(f'Demo workspace is ready for {user.email}.'))
