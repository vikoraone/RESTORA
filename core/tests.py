from django.test import TestCase
from accounts.models import User
from core.models import Company,Membership,Outlet
class FoundationTests(TestCase):
 def setUp(self): self.user=User.objects.create_user(username='owner',email='owner@example.com',password='Strong-test-password-123'); self.client.force_login(self.user)
 def test_dashboard_requires_login(self):
  self.client.logout(); self.assertEqual(self.client.get('/').status_code,302)
 def test_company_creation_assigns_owner_and_audit(self):
  response=self.client.post('/api/companies/',{'name':'RESTORA Demo'},content_type='application/json'); self.assertEqual(response.status_code,201); company=Company.objects.get(); self.assertEqual(company.memberships.get().role,Membership.Role.OWNER); self.assertEqual(company.audit_logs.count(),1)
 def test_outlet_creation_update_and_audit(self):
  company=Company.objects.create(name='Demo'); Membership.objects.create(company=company,user=self.user,role='owner'); response=self.client.post('/api/outlets/',{'company':str(company.id),'name':'Central','code':'CTR'},content_type='application/json'); self.assertEqual(response.status_code,201)
  changed=self.client.patch(f"/api/outlets/{response.json()['id']}/",{'name':'Central updated'},content_type='application/json')
  self.assertEqual(changed.status_code,200); self.assertEqual(company.audit_logs.count(),2)
  self.assertEqual(self.client.delete(f"/api/outlets/{response.json()['id']}/").status_code,405)
 def test_owner_can_add_existing_company_member_and_cannot_remove_last_owner(self):
  company=Company.objects.create(name='Member test'); Membership.objects.create(company=company,user=self.user,role=Membership.Role.OWNER)
  staff=User.objects.create_user(username='member',email='member@example.com',password='Strong-test-password-456')
  added=self.client.post('/api/memberships/',{'company':str(company.pk),'email':staff.email,'role':Membership.Role.STAFF},content_type='application/json')
  self.assertEqual(added.status_code,201,added.content)
  self.assertEqual(added.json()['member_email'],staff.email)
  denied=self.client.delete(f"/api/memberships/{company.memberships.get(user=self.user).pk}/")
  self.assertEqual(denied.status_code,400)
  self.assertEqual(company.memberships.filter(role=Membership.Role.OWNER).count(),1)
 def test_staff_cannot_manage_company_profile_or_memberships(self):
  company=Company.objects.create(name='Role test'); Membership.objects.create(company=company,user=self.user,role=Membership.Role.STAFF)
  outlet=Outlet.objects.create(company=company,name='Outlet',code='OUT')
  update=self.client.patch(f'/api/companies/{company.pk}/',{'name':'Changed'},content_type='application/json')
  self.assertEqual(update.status_code,403)
  outlet_update=self.client.patch(f'/api/outlets/{outlet.pk}/',{'name':'Changed'},content_type='application/json')
  self.assertEqual(outlet_update.status_code,403)
  new_user=User.objects.create_user(username='newmember',email='newmember@example.com',password='Strong-test-password-456')
  create=self.client.post('/api/memberships/',{'company':str(company.pk),'email':new_user.email,'role':Membership.Role.STAFF},content_type='application/json')
  self.assertEqual(create.status_code,400)
 def test_staff_cannot_create_outlet(self):
  company=Company.objects.create(name='Demo'); Membership.objects.create(company=company,user=self.user,role='staff'); response=self.client.post('/api/outlets/',{'company':str(company.id),'name':'Central','code':'CTR'},content_type='application/json'); self.assertEqual(response.status_code,400)
 def test_health(self): self.assertEqual(self.client.get('/api/health/').json()['status'],'ok')
 def test_api_documentation_and_demo_setup_are_available_and_repeatable(self):
  self.assertEqual(self.client.get('/api/schema/').status_code,200)
  self.assertEqual(self.client.get('/api/docs/').status_code,200)
  from django.core.management import call_command
  call_command('seed_demo',email=self.user.email,verbosity=0)
  call_command('seed_demo',email=self.user.email,verbosity=0)
  company=Company.objects.get(name=f'RESTORA Demo Hospitality ({self.user.email})')
  self.assertEqual(company.outlets.count(),1)
  self.assertEqual(company.customers.count(),1)
  self.assertEqual(company.outlets.get().inventoryitems.count(),1)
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
