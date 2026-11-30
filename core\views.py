from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from django.shortcuts import render
from django.contrib.auth import login
from django.db import transaction
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods
from accounts.forms import CompanyRegistrationForm
from accounts.models import User
from .models import Company,Outlet,Membership,AuditLog
from .serializers import CompanySerializer,OutletSerializer
class CompanyViewSet(viewsets.ModelViewSet):
 lookup_value_regex=r'[0-9a-fA-F-]{36}'
 serializer_class=CompanySerializer; permission_classes=[IsAuthenticated]
 def get_queryset(self): return Company.objects.filter(memberships__user=self.request.user).distinct()
 def perform_create(self,serializer):
  company=serializer.save(); Membership.objects.create(company=company,user=self.request.user,role=Membership.Role.OWNER); AuditLog.objects.create(company=company,actor=self.request.user,action='company.created',target_type='Company',target_id=str(company.id))
  from finance.services import ensure_chart
  ensure_chart(company)
class OutletViewSet(viewsets.ModelViewSet):
 lookup_value_regex=r'[0-9a-fA-F-]{36}'
 serializer_class=OutletSerializer; permission_classes=[IsAuthenticated]
 def get_queryset(self): return Outlet.objects.filter(company__memberships__user=self.request.user).distinct()
 def perform_create(self,serializer):
  company=serializer.validated_data['company']
  membership=Membership.objects.filter(company=company,user=self.request.user).first()
  if membership is None or membership.role not in (Membership.Role.OWNER,Membership.Role.ADMIN):
   from rest_framework.exceptions import PermissionDenied
   raise PermissionDenied('Only company owners and administrators may create outlets.')
  outlet=serializer.save(); AuditLog.objects.create(company=outlet.company,actor=self.request.user,action='outlet.created',target_type='Outlet',target_id=str(outlet.id))
def dashboard(request):
 if not request.user.is_authenticated:
  from django.shortcuts import redirect
  return redirect('/accounts/login/?next=/')
 companies=Company.objects.filter(memberships__user=request.user).distinct()
 outlets=Outlet.objects.filter(company__in=companies)
 from operations.models import DiningTable, InventoryItem, Invoice, KitchenTicket, Reservation, RestaurantOrder
 inventory=InventoryItem.objects.filter(outlet__in=outlets,is_active=True)
 from django.db.models import Sum
 from django.utils import timezone
 sales=Invoice.objects.filter(outlet__in=outlets,issued_at__date=timezone.localdate()).aggregate(total=Sum('total'))['total'] or 0
 summary={'open_orders':RestaurantOrder.objects.filter(outlet__in=outlets,status__in=['open','sent','served']).count(),'reservations':Reservation.objects.filter(outlet__in=outlets,status='booked').count(),'kitchen':KitchenTicket.objects.filter(order__outlet__in=outlets,status__in=['queued','preparing']).count(),'tables':DiningTable.objects.filter(outlet__in=outlets,status='available').count(),'low_stock':sum(1 for item in inventory if item.on_hand <= item.reorder_level),'today_sales':sales}
 return render(request,'dashboard.html',{'companies':companies,'outlets':outlets,'summary':summary})


@require_http_methods(['GET','POST'])
def register_company(request):
 if request.user.is_authenticated: return redirect('dashboard')
 form=CompanyRegistrationForm(request.POST or None)
 if request.method=='POST' and form.is_valid():
  from finance.services import ensure_chart
  with transaction.atomic():
   data=form.cleaned_data
   username=data['email']
   user=User.objects.create_user(username=username,email=data['email'],password=data['password1'],first_name=data['owner_name'])
   company=Company.objects.create(name=data['company_name'],legal_name=data['legal_name'],gstin=data['gstin'],gst_state_code=data['gst_state_code'])
   Membership.objects.create(company=company,user=user,role=Membership.Role.OWNER)
   AuditLog.objects.create(company=company,actor=user,action='company.registered',target_type='Company',target_id=str(company.pk))
   ensure_chart(company)
  login(request,user)
  return redirect('dashboard')
 return render(request,'registration/register.html',{'form':form})
