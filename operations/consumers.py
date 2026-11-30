from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from core.models import Outlet
from .models import KitchenTicket


class KitchenTicketConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user=self.scope.get('user')
        if not user or not user.is_authenticated:
            await self.close(code=4401); return
        self.outlet_id=self.scope['url_route']['kwargs']['outlet_id']
        if not await self.can_access_outlet(user.pk,self.outlet_id):
            await self.close(code=4403); return
        self.group_name=f'kitchen_{self.outlet_id.hex}'
        await self.channel_layer.group_add(self.group_name,self.channel_name)
        await self.accept()
        await self.send_json({'type':'snapshot','tickets':await self.get_tickets(self.outlet_id)})

    async def disconnect(self,close_code):
        if hasattr(self,'group_name'): await self.channel_layer.group_discard(self.group_name,self.channel_name)

    async def receive_json(self,content,**kwargs):
        await self.close(code=4400)

    async def kitchen_ticket(self,event):
        await self.send_json(event['payload'])

    @database_sync_to_async
    def can_access_outlet(self,user_id,outlet_id):
        return Outlet.objects.filter(pk=outlet_id,company__memberships__user_id=user_id).exists()

    @database_sync_to_async
    def get_tickets(self,outlet_id):
        tickets=KitchenTicket.objects.filter(order__outlet_id=outlet_id,status__in=['queued','preparing','ready']).prefetch_related('lines').order_by('created_at')
        return [{'id':str(ticket.pk),'order_id':str(ticket.order_id),'status':ticket.status,'created_at':ticket.created_at.isoformat(),'lines':[{'name':line.item_name,'quantity':line.quantity,'notes':line.order_line.notes} for line in ticket.lines.all()]} for ticket in tickets]
