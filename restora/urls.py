from django.urls import path, include
from django.contrib import admin
from django.http import JsonResponse
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from core.views import CompanyViewSet, MembershipViewSet, OutletViewSet, dashboard, register_company
from operations import views as ops
from finance import views as finance_views
from operations.public_views import public_order
router=DefaultRouter(); router.register('companies',CompanyViewSet,basename='company'); router.register('outlets',OutletViewSet,basename='outlet'); router.register('memberships',MembershipViewSet,basename='membership')
router.register('operations/summary',ops.DashboardSummaryViewSet,basename='operations-summary')
router.register('operations/customers',ops.CustomerViewSet,basename='operations-customers')
router.register('operations/tables',ops.DiningTableViewSet,basename='operations-tables')
router.register('operations/reservations',ops.ReservationViewSet,basename='operations-reservations')
router.register('operations/menu-categories',ops.MenuCategoryViewSet,basename='operations-menu-categories')
router.register('operations/menu-items',ops.MenuItemViewSet,basename='operations-menu-items')
router.register('operations/orders',ops.RestaurantOrderViewSet,basename='operations-orders')
router.register('operations/invoices',ops.InvoiceViewSet,basename='operations-invoices')
router.register('operations/kitchen-tickets',ops.KitchenTicketViewSet,basename='operations-kitchen-tickets')
router.register('operations/inventory-items',ops.InventoryItemViewSet,basename='operations-inventory-items')
router.register('operations/recipes',ops.RecipeIngredientViewSet,basename='operations-recipes')
router.register('operations/stock-movements',ops.StockMovementViewSet,basename='operations-stock-movements')
router.register('operations/purchase-orders',ops.PurchaseOrderViewSet,basename='operations-purchase-orders')
router.register('operations/rooms',ops.RoomViewSet,basename='operations-rooms')
router.register('operations/housekeeping',ops.HousekeepingTaskViewSet,basename='operations-housekeeping')
router.register('operations/room-bookings',ops.RoomBookingViewSet,basename='operations-room-bookings')
router.register('operations/banquet-events',ops.BanquetEventViewSet,basename='operations-banquet-events')
router.register('operations/staff',ops.StaffProfileViewSet,basename='operations-staff')
router.register('operations/shifts',ops.StaffShiftViewSet,basename='operations-shifts')
router.register('operations/payroll-runs',ops.PayrollRunViewSet,basename='operations-payroll-runs')
router.register('operations/payroll-entries',ops.PayrollEntryViewSet,basename='operations-payroll-entries')
router.register('finance/accounts',finance_views.AccountViewSet,basename='finance-accounts')
router.register('finance/journals',finance_views.JournalEntryViewSet,basename='finance-journals')
def health(request): return JsonResponse({'status':'ok','service':'restora'})
urlpatterns=[path('admin/',admin.site.urls),path('api/health/',health),path('api/token/',TokenObtainPairView.as_view()),path('api/token/refresh/',TokenRefreshView.as_view()),path('api/schema/',SpectacularAPIView.as_view(),name='schema'),path('api/docs/',SpectacularSwaggerView.as_view(url_name='schema'),name='swagger-ui'),path('api/finance/trial-balance/',finance_views.TrialBalanceView.as_view(),name='trial-balance'),path('api/',include(router.urls)),path('accounts/register/',register_company,name='register-company'),path('accounts/',include('django.contrib.auth.urls')),path('order/<uuid:outlet_id>/',public_order,name='public-order'),path('',dashboard,name='dashboard')]
