from rest_framework import viewsets
from rest_framework.permissions import BasePermission, IsAuthenticated, SAFE_METHODS
from django.shortcuts import render
from django.contrib.auth import login
from django.db import transaction
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods
from accounts.forms import CompanyRegistrationForm
from accounts.models import User
from .models import Company,Outlet,Membership,AuditLog
from .serializers import CompanySerializer,MembershipSerializer,OutletSerializer


class CompanyOwnerOrAdminPermission(BasePermission):
 def has_permission(self,request,view): return request.user.is_authenticated
 def has_object_permission(self,request,view,obj):
  if request.method in SAFE_METHODS: return True
  company=obj if isinstance(obj,Company) else obj.company
  return Membership.objects.filter(company=company,user=request.user,role__in=[Membership.Role.OWNER,Membership.Role.ADMIN]).exists()


class MembershipManagementPermission(BasePermission):
 def has_permission(self,request,view): return request.user.is_authenticated
 def has_object_permission(self,request,view,obj):
  if request.method in SAFE_METHODS: return True
  actor=Membership.objects.filter(company=obj.company,user=request.user).first()
  if actor is None or actor.role not in (Membership.Role.OWNER,Membership.Role.ADMIN): return False
  return obj.role!=Membership.Role.OWNER or actor.role==Membership.Role.OWNER


class CompanyViewSet(viewsets.ModelViewSet):
 lookup_value_regex=r'[0-9a-fA-F-]{36}'
 serializer_class=CompanySerializer; permission_classes=[CompanyOwnerOrAdminPermission]; http_method_names=['get','post','put','patch','head','options']
 def get_queryset(self): return Company.objects.filter(memberships__user=self.request.user).distinct()
 @transaction.atomic
 def perform_create(self,serializer):
  company=serializer.save(); Membership.objects.create(company=company,user=self.request.user,role=Membership.Role.OWNER); AuditLog.objects.create(company=company,actor=self.request.user,action='company.created',target_type='Company',target_id=str(company.id))
  from finance.services import ensure_chart
  ensure_chart(company)
 def perform_update(self,serializer):
  company=serializer.save()
  AuditLog.objects.create(company=company,actor=self.request.user,action='company.updated',target_type='Company',target_id=str(company.pk))
class OutletViewSet(viewsets.ModelViewSet):
 lookup_value_regex=r'[0-9a-fA-F-]{36}'
 serializer_class=OutletSerializer; permission_classes=[CompanyOwnerOrAdminPermission]; http_method_names=['get','post','patch','put','head','options']
 def get_queryset(self): return Outlet.objects.filter(company__memberships__user=self.request.user).distinct()
 def perform_create(self,serializer):
  company=serializer.validated_data['company']
  membership=Membership.objects.filter(company=company,user=self.request.user).first()
  if membership is None or membership.role not in (Membership.Role.OWNER,Membership.Role.ADMIN):
   from rest_framework.exceptions import PermissionDenied
   raise PermissionDenied('Only company owners and administrators may create outlets.')
  outlet=serializer.save(); AuditLog.objects.create(company=outlet.company,actor=self.request.user,action='outlet.created',target_type='Outlet',target_id=str(outlet.id))
 def perform_update(self,serializer):
  outlet=serializer.save()
  AuditLog.objects.create(company=outlet.company,actor=self.request.user,action='outlet.updated',target_type='Outlet',target_id=str(outlet.pk))


class MembershipViewSet(viewsets.ModelViewSet):
 lookup_value_regex=r'[0-9a-fA-F-]{36}'
 serializer_class=MembershipSerializer; permission_classes=[MembershipManagementPermission]; http_method_names=['get','post','patch','delete','head','options']
 def get_queryset(self): return Membership.objects.filter(company__memberships__user=self.request.user).select_related('company','user').distinct()
 def perform_create(self,serializer):
  member=serializer.save()
  AuditLog.objects.create(company=member.company,actor=self.request.user,action='membership.created',target_type='Membership',target_id=str(member.pk),metadata={'role':member.role,'user_id':str(member.user_id)})
 @transaction.atomic
 def perform_update(self,serializer):
  member=serializer.instance; actor=Membership.objects.filter(company=member.company,user=self.request.user).first()
  Company.objects.select_for_update().get(pk=member.company_id)
  next_role=serializer.validated_data.get('role',member.role)
  if member.role==Membership.Role.OWNER and next_role!=Membership.Role.OWNER and member.company.memberships.filter(role=Membership.Role.OWNER).count()<=1:
   from rest_framework.exceptions import ValidationError
   raise ValidationError({'role':'A company must always have at least one owner.'})
  if actor and actor.role!=Membership.Role.OWNER and member.role==Membership.Role.OWNER:
   from rest_framework.exceptions import PermissionDenied
   raise PermissionDenied('Only an owner can change another owner membership.')
  updated=serializer.save()
  AuditLog.objects.create(company=updated.company,actor=self.request.user,action='membership.updated',target_type='Membership',target_id=str(updated.pk),metadata={'role':updated.role,'user_id':str(updated.user_id)})
 @transaction.atomic
 def perform_destroy(self,instance):
  actor=Membership.objects.filter(company=instance.company,user=self.request.user).first()
  Company.objects.select_for_update().get(pk=instance.company_id)
  if actor and actor.role!=Membership.Role.OWNER and instance.role==Membership.Role.OWNER:
   from rest_framework.exceptions import PermissionDenied
   raise PermissionDenied('Only an owner can remove another owner membership.')
  if instance.role==Membership.Role.OWNER and instance.company.memberships.filter(role=Membership.Role.OWNER).count()<=1:
   from rest_framework.exceptions import ValidationError
   raise ValidationError('A company must always have at least one owner.')
  AuditLog.objects.create(company=instance.company,actor=self.request.user,action='membership.deleted',target_type='Membership',target_id=str(instance.pk),metadata={'role':instance.role,'user_id':str(instance.user_id)})
  instance.delete()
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
