from django.test import TestCase
from accounts.models import User
from core.models import Company,Membership
class FoundationTests(TestCase):
 def setUp(self): self.user=User.objects.create_user(username='owner',email='owner@example.com',password='Strong-test-password-123'); self.client.force_login(self.user)
 def test_dashboard_requires_login(self):
  self.client.logout(); self.assertEqual(self.client.get('/').status_code,302)
 def test_company_creation_assigns_owner_and_audit(self):
  response=self.client.post('/api/companies/',{'name':'RESTORA Demo'},content_type='application/json'); self.assertEqual(response.status_code,201); company=Company.objects.get(); self.assertEqual(company.memberships.get().role,Membership.Role.OWNER); self.assertEqual(company.audit_logs.count(),1)
 def test_outlet_creation_and_audit(self):
  company=Company.objects.create(name='Demo'); Membership.objects.create(company=company,user=self.user,role='owner'); response=self.client.post('/api/outlets/',{'company':str(company.id),'name':'Central','code':'CTR'},content_type='application/json'); self.assertEqual(response.status_code,201); self.assertEqual(company.audit_logs.count(),1)
 def test_staff_cannot_create_outlet(self):
  company=Company.objects.create(name='Demo'); Membership.objects.create(company=company,user=self.user,role='staff'); response=self.client.post('/api/outlets/',{'company':str(company.id),'name':'Central','code':'CTR'},content_type='application/json'); self.assertEqual(response.status_code,400)
 def test_health(self): self.assertEqual(self.client.get('/api/health/').json()['status'],'ok')
 def test_company_registration_creates_owner_and_signs_in(self):
  self.client.logout()
  response=self.client.post('/accounts/register/',{'company_name':'New Hospitality Co','legal_name':'New Hospitality Private Limited','gstin':'27ABCDE1234F1Z5','gst_state_code':'27','owner_name':'Sam Owner','email':'sam@example.com','password1':'RESTORA!Launch-9481','password2':'RESTORA!Launch-9481'})
  self.assertEqual(response.status_code,302,getattr(response.context.get('form'),'errors',None) if response.context else None)
  company=Company.objects.get(name='New Hospitality Co')
  self.assertEqual(company.memberships.get().role,Membership.Role.OWNER)
  self.assertEqual(company.accounts.count(),9)
  self.assertEqual(self.client.get('/').status_code,200)
 def test_password_change_and_reset_pages_are_available(self):
  self.assertEqual(self.client.get('/accounts/password_change/').status_code,200)
  self.assertEqual(self.client.get('/accounts/password_reset/').status_code,200)
