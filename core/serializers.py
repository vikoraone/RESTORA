from django.contrib.auth import get_user_model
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


class MembershipSerializer(serializers.ModelSerializer):
 email=serializers.EmailField(write_only=True,required=False)
 member_email=serializers.EmailField(source='user.email',read_only=True)
 class Meta:
  model=Membership; fields=['id','company','member_email','email','role','created_at']; read_only_fields=['id','created_at','member_email']
 def get_fields(self):
  fields=super().get_fields()
  fields['email'].required=self.instance is None
  return fields
 def validate_company(self,company):
  membership=Membership.objects.filter(company=company,user=self.context['request'].user).first()
  if membership is None or membership.role not in (Membership.Role.OWNER,Membership.Role.ADMIN): raise serializers.ValidationError('Only company owners and administrators can manage memberships.')
  return company
 def validate_email(self,email):
  email=email.strip().lower()
  User=get_user_model()
  try: target=User.objects.get(email__iexact=email)
  except User.DoesNotExist: raise serializers.ValidationError('Create the user account first, then add them to this company.')
  company=self.initial_data.get('company',getattr(self.instance,'company_id',None))
  if Membership.objects.filter(company_id=company,user=target).exclude(pk=getattr(self.instance,'pk',None)).exists(): raise serializers.ValidationError('This user is already a member of the company.')
  self._target_user=target
  return email
 def validate_role(self,role):
  if role==Membership.Role.OWNER:
   company_id=self.initial_data.get('company',getattr(self.instance,'company_id',None))
   actor_membership=Membership.objects.filter(company_id=company_id,user=self.context['request'].user).first()
   if actor_membership is None or actor_membership.role!=Membership.Role.OWNER: raise serializers.ValidationError('Only an owner can assign the owner role.')
  return role
 def create(self,validated_data):
  validated_data.pop('email',None)
  validated_data['user']=self._target_user
  return super().create(validated_data)
 def update(self,instance,validated_data):
  if 'email' in validated_data: raise serializers.ValidationError({'email':'A membership cannot be moved to another user.'})
  return super().update(instance,validated_data)
