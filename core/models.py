import uuid
from django.conf import settings
from django.db import models
class Company(models.Model):
 id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
 name=models.CharField(max_length=200); legal_name=models.CharField(max_length=200,blank=True); gstin=models.CharField(max_length=15,blank=True); gst_state_code=models.CharField(max_length=2,blank=True); created_at=models.DateTimeField(auto_now_add=True)
 def __str__(self): return self.name
class Membership(models.Model):
 class Role(models.TextChoices): OWNER='owner','Owner'; ADMIN='administrator','Administrator'; STAFF='staff','Staff'
 id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
 company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='memberships'); user=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name='memberships'); role=models.CharField(max_length=20,choices=Role.choices,default=Role.STAFF); created_at=models.DateTimeField(auto_now_add=True)
 class Meta: unique_together=[('company','user')]
class Outlet(models.Model):
 id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
 company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='outlets'); name=models.CharField(max_length=200); code=models.CharField(max_length=40); address=models.TextField(blank=True); gst_state_code=models.CharField(max_length=2,blank=True); is_active=models.BooleanField(default=True); created_at=models.DateTimeField(auto_now_add=True)
 class Meta: unique_together=[('company','code')]
 def __str__(self): return f'{self.company.name} — {self.name}'
class AuditLog(models.Model):
 id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
 company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='audit_logs'); actor=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.SET_NULL); action=models.CharField(max_length=100); target_type=models.CharField(max_length=100); target_id=models.CharField(max_length=100); metadata=models.JSONField(default=dict,blank=True); created_at=models.DateTimeField(auto_now_add=True)
