from django.urls import path

from .consumers import KitchenTicketConsumer

websocket_urlpatterns=[path('ws/outlets/<uuid:outlet_id>/kitchen/',KitchenTicketConsumer.as_asgi())]
