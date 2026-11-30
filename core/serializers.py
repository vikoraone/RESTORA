from rest_framework import serializers
from .models import Company,Outlet,Membership
class CompanySerializer(serializers.ModelSerializer):
 class Meta: model=Company; fields=['id','name','legal_name','gstin','gst_state_code','created_at']; read_only_fields=['id','created_at']
 def validate(self,attrs):
  gstin=attrs.get('gstin',getattr(self.instance,'gstin','')); state=attrs.get('gst_state_code',getattr(self.instance,'gst_state_code',''))
  if gstin and state and (not gstin[:2].isdigit() or gstin[:2]!=state): raise serializers.ValidationError({'gstin':'GSTIN prefix must match the company GST state code.'})
  return attrs
class OutletSerializer(serializers.ModelSerializer):
 class Meta: model=Outlet; fields=['id','company','name','code','address','gst_state_code','is_active','created_at']; read_only_fields=['id','created_at']
 def validate(self,attrs):
  company=attrs.get('company',getattr(self.instance,'company',None)); state=attrs.get('gst_state_code',getattr(self.instance,'gst_state_code',''))
  membership=Membership.objects.filter(company=company,user=self.context['request'].user).first()
  if membership is None or membership.role not in (Membership.Role.OWNER,Membership.Role.ADMIN): raise serializers.ValidationError({'company':'Company owner or administrator access is required.'})
  return attrs
 def validate_company(self,company):
  membership=Membership.objects.filter(company=company,user=self.context['request'].user).first()
  if membership is None: raise serializers.ValidationError('You are not a member of this company.')
  if self.context['request'].method not in ('GET','HEAD','OPTIONS') and membership.role not in (Membership.Role.OWNER,Membership.Role.ADMIN): raise serializers.ValidationError('Only owners and administrators may manage outlets.')
  return company
