from django.conf import settings
from django.test import Client, TransactionTestCase
from channels.testing import WebsocketCommunicator
from asgiref.sync import sync_to_async

from accounts.models import User
from core.models import Company, Membership, Outlet
from operations.models import MenuCategory, MenuItem
from restora.asgi import application


def authenticated_client(user):
    client=Client(); client.force_login(user); return client,client.cookies[settings.SESSION_COOKIE_NAME].value


class KitchenWebSocketTests(TransactionTestCase):
    def setUp(self):
        self.user=User.objects.create_user(username='kitchen-owner',email='kitchen@example.com',password='Strong-test-password-123')
        self.company=Company.objects.create(name='Realtime Kitchen')
        Membership.objects.create(company=self.company,user=self.user,role=Membership.Role.OWNER)
        self.outlet=Outlet.objects.create(company=self.company,name='Kitchen outlet',code='KIT')
        category=MenuCategory.objects.create(outlet=self.outlet,name='Mains')
        self.item=MenuItem.objects.create(outlet=self.outlet,category=category,name='Dosa',price='5.00')

    async def test_authenticated_outlet_connection_receives_kot_events(self):
        client,cookie=await sync_to_async(authenticated_client,thread_sensitive=True)(self.user)
        communicator=WebsocketCommunicator(application,f'/ws/outlets/{self.outlet.pk}/kitchen/',headers=[(b'origin',b'http://localhost'),(b'cookie',f'{settings.SESSION_COOKIE_NAME}={cookie}'.encode())])
        connected,_=await communicator.connect(); self.assertTrue(connected)
        snapshot=await communicator.receive_json_from(timeout=2); self.assertEqual(snapshot,{'type':'snapshot','tickets':[]})
        response=await sync_to_async(client.post,thread_sensitive=True)('/api/operations/orders/',{'outlet':str(self.outlet.pk),'channel':'dine_in','lines':[{'menu_item':str(self.item.pk),'quantity':1}]},content_type='application/json')
        self.assertEqual(response.status_code,201,response.content)
        response=await sync_to_async(client.post,thread_sensitive=True)(f"/api/operations/orders/{response.json()['id']}/send-to-kitchen/",{},content_type='application/json')
        self.assertEqual(response.status_code,201,response.content)
        pushed=await communicator.receive_json_from(timeout=2)
        self.assertEqual(pushed['status'],'queued'); self.assertEqual(pushed['lines'][0]['item_name'],'Dosa')
        await communicator.disconnect()

    async def test_other_users_cannot_subscribe_to_outlet_kitchen(self):
        stranger=await sync_to_async(User.objects.create_user,thread_sensitive=True)(username='other-owner',email='other@example.com',password='Strong-test-password-456')
        client,cookie=await sync_to_async(authenticated_client,thread_sensitive=True)(stranger)
        communicator=WebsocketCommunicator(application,f'/ws/outlets/{self.outlet.pk}/kitchen/',headers=[(b'origin',b'http://localhost'),(b'cookie',f'{settings.SESSION_COOKIE_NAME}={cookie}'.encode())])
        connected,_=await communicator.connect(); self.assertFalse(connected)
        await communicator.wait()
